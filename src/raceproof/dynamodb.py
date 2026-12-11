"""DynamoDB backend for the Store interface.

Two tables, both on-demand (PAY_PER_REQUEST):
  <prefix>-plans      PK generation (N); attribute ips (L of S)
  <prefix>-endpoints  PK endpoint (S);   attribute generation (N)

Every read is strongly consistent (ConsistentRead=True), see DECISIONS.md
D11. The conditional operations are single DynamoDB calls, so the check and
the write happen atomically on the server:

  Fix A  set_endpoint_if_newer   UpdateItem + ConditionExpression
  Fix B  delete_plan_if_unused   TransactWriteItems: ConditionCheck per
                                 endpoint + Delete of the plan

Safety: the store only talks to DynamoDB Local (http://localhost or
http://127.0.0.1) unless allow_real_aws=True is passed explicitly. For a
local endpoint it uses fixed dummy credentials, so it never reads ~/.aws.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Sequence
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError

from raceproof.store import EndpointState, Plan, Store

LOCAL_HOSTS = ("localhost", "127.0.0.1")
MAX_TRANSACTION_ITEMS = 100  # TransactWriteItems limit (D8)
MAX_ENDPOINTS_PER_DELETE = MAX_TRANSACTION_ITEMS - 1  # one slot is the Delete


def is_local_endpoint(endpoint_url: str | None) -> bool:
    if not endpoint_url:
        return False
    u = urlparse(endpoint_url)
    return u.scheme == "http" and u.hostname in LOCAL_HOSTS


class DynamoDBStore(Store):
    def __init__(
        self,
        endpoint_url: str | None,
        *,
        table_prefix: str = "raceproof",
        region_name: str = "us-east-1",
        allow_real_aws: bool = False,
    ) -> None:
        local = is_local_endpoint(endpoint_url)
        if not local and not allow_real_aws:
            raise ValueError(
                f"refusing endpoint {endpoint_url!r}: only http://localhost or "
                "http://127.0.0.1 (DynamoDB Local) is allowed unless "
                "allow_real_aws=True"
            )
        kwargs: dict = {"region_name": region_name}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        if local:
            # Fixed dummy credentials: DynamoDB Local accepts any, and passing
            # them explicitly means the default chain (~/.aws, env) is unused.
            kwargs["aws_access_key_id"] = "local"
            kwargs["aws_secret_access_key"] = "local"
        self._client = boto3.client("dynamodb", **kwargs)
        self.plans_table = f"{table_prefix}-plans"
        self.endpoints_table = f"{table_prefix}-endpoints"
        # Every API call made through this client, by operation name (one per
        # HTTP request: each Scan page and each retry attempt counts). Used for
        # cost estimates and the AWS demo's request cap (D14).
        self.request_counts: Counter[str] = Counter()
        self._count_lock = threading.Lock()
        self._client.meta.events.register("before-send.dynamodb", self._count_request)

    def _count_request(self, request, **kwargs) -> None:
        target = request.headers.get("X-Amz-Target", b"")
        if isinstance(target, bytes):
            target = target.decode()
        with self._count_lock:
            self.request_counts[target.rsplit(".", 1)[-1] or "unknown"] += 1

    # --- table lifecycle (tests and demo) ---
    def create_tables(self) -> None:
        for name, key, typ in (
            (self.plans_table, "generation", "N"),
            (self.endpoints_table, "endpoint", "S"),
        ):
            self._client.create_table(
                TableName=name,
                KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": key, "AttributeType": typ}],
                BillingMode="PAY_PER_REQUEST",
            )
        for name in (self.plans_table, self.endpoints_table):
            self._client.get_waiter("table_exists").wait(TableName=name)

    def delete_tables(self) -> None:
        for name in (self.plans_table, self.endpoints_table):
            try:
                self._client.delete_table(TableName=name)
            except ClientError as e:
                if e.response["Error"]["Code"] != "ResourceNotFoundException":
                    raise

    def clear_tables(self) -> int:
        """Delete every item in both tables; return how many were deleted.

        For reusing existing tables between runs (the AWS demo) instead of
        creating new ones. Consistent Scan of keys only, then BatchWriteItem
        deletes in chunks of 25, retrying unprocessed items.
        """
        deleted = 0
        for table, key in ((self.plans_table, "generation"), (self.endpoints_table, "endpoint")):
            keys: list[dict] = []
            for page in self._client.get_paginator("scan").paginate(
                TableName=table,
                ProjectionExpression="#k",
                ExpressionAttributeNames={"#k": key},
                ConsistentRead=True,
            ):
                keys += [{key: item[key]} for item in page["Items"]]
            for i in range(0, len(keys), 25):
                pending = {table: [{"DeleteRequest": {"Key": k}} for k in keys[i:i + 25]]}
                while pending:
                    resp = self._client.batch_write_item(RequestItems=pending)
                    pending = resp.get("UnprocessedItems") or {}
            deleted += len(keys)
        return deleted

    # --- plans table ---
    def put_plan(self, plan: Plan) -> None:
        self._client.put_item(
            TableName=self.plans_table,
            Item={
                "generation": {"N": str(plan.generation)},
                "ips": {"L": [{"S": ip} for ip in plan.ips]},
            },
        )

    def get_plan(self, generation: int) -> Plan | None:
        item = self._client.get_item(
            TableName=self.plans_table,
            Key={"generation": {"N": str(generation)}},
            ConsistentRead=True,
        ).get("Item")
        if item is None:
            return None
        return Plan(
            generation=int(item["generation"]["N"]),
            ips=tuple(v["S"] for v in item["ips"]["L"]),
        )

    def _scan_generations(self) -> list[int]:
        # Strongly consistent Scan of the key only. Cost grows with the
        # number of plans stored; cleanup keeps that small (D11).
        gens: list[int] = []
        paginator = self._client.get_paginator("scan")
        for page in paginator.paginate(
            TableName=self.plans_table,
            ProjectionExpression="#g",
            ExpressionAttributeNames={"#g": "generation"},
            ConsistentRead=True,
        ):
            gens += [int(i["generation"]["N"]) for i in page["Items"]]
        return gens

    def latest_generation(self) -> int:
        return max(self._scan_generations(), default=0)

    def list_generations(self) -> list[int]:
        return sorted(self._scan_generations())

    def delete_plan(self, generation: int) -> None:
        # Unconditional (buggy cleanup). Deleting a missing item is a no-op.
        self._client.delete_item(
            TableName=self.plans_table,
            Key={"generation": {"N": str(generation)}},
        )

    def delete_plan_if_unused(self, generation: int, endpoints: Sequence[str]) -> bool:
        """Fix B: one transaction, all-or-nothing.

        A ConditionCheck per endpoint passes if the endpoint item has no
        generation (never applied, or no item at all) or a different one.
        """
        eps = list(dict.fromkeys(endpoints))  # one action per item allowed
        if len(eps) > MAX_ENDPOINTS_PER_DELETE:
            raise ValueError(
                f"{len(eps)} endpoints: a conditional delete covers at most "
                f"{MAX_ENDPOINTS_PER_DELETE} (TransactWriteItems limit "
                f"{MAX_TRANSACTION_ITEMS} actions, D8)"
            )
        g = {"N": str(generation)}
        items: list[dict] = [
            {
                "ConditionCheck": {
                    "TableName": self.endpoints_table,
                    "Key": {"endpoint": {"S": ep}},
                    "ConditionExpression": "attribute_not_exists(#g) OR #g <> :g",
                    "ExpressionAttributeNames": {"#g": "generation"},
                    "ExpressionAttributeValues": {":g": g},
                }
            }
            for ep in eps
        ]
        items.append({"Delete": {"TableName": self.plans_table, "Key": {"generation": g}}})
        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as e:
            if e.response["Error"]["Code"] == "TransactionCanceledException":
                return False  # in use (or a conflicting transaction): not deleted
            raise
        return True

    # --- endpoints table ---
    def get_endpoint(self, endpoint: str) -> EndpointState:
        item = self._client.get_item(
            TableName=self.endpoints_table,
            Key={"endpoint": {"S": endpoint}},
            ConsistentRead=True,
        ).get("Item")
        gen = int(item["generation"]["N"]) if item and "generation" in item else 0
        return EndpointState(active_generation=gen)

    def set_endpoint(self, endpoint: str, generation: int) -> None:
        # Unconditional (buggy Enactor).
        self._client.put_item(
            TableName=self.endpoints_table,
            Item={"endpoint": {"S": endpoint}, "generation": {"N": str(generation)}},
        )

    def set_endpoint_if_newer(self, endpoint: str, generation: int) -> bool:
        """Fix A: compare-and-set, checked by DynamoDB at write time."""
        try:
            self._client.update_item(
                TableName=self.endpoints_table,
                Key={"endpoint": {"S": endpoint}},
                UpdateExpression="SET #g = :g",
                ConditionExpression="attribute_not_exists(#g) OR #g < :g",
                ExpressionAttributeNames={"#g": "generation"},
                ExpressionAttributeValues={":g": {"N": str(generation)}},
            )
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True
