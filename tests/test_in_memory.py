from raceproof.in_memory import InMemoryStore
from raceproof.store import Plan


def make_plan(generation: int) -> Plan:
    return Plan(generation=generation, ips=(f"10.0.0.{generation}",))


def test_empty_store():
    s = InMemoryStore()
    assert s.latest_generation() == 0
    assert s.list_generations() == []
    assert s.get_plan(1) is None


def test_put_and_get_plan():
    s = InMemoryStore()
    s.put_plan(make_plan(1))
    assert s.get_plan(1) == make_plan(1)


def test_latest_and_list_ignore_insert_order():
    s = InMemoryStore()
    for g in (3, 1, 2):
        s.put_plan(make_plan(g))
    assert s.latest_generation() == 3
    assert s.list_generations() == [1, 2, 3]


def test_delete_plan_is_idempotent():
    s = InMemoryStore()
    s.put_plan(make_plan(1))
    s.delete_plan(1)
    s.delete_plan(1)  # second delete must not raise
    assert s.get_plan(1) is None
    assert s.latest_generation() == 0


def test_unknown_endpoint_has_generation_zero():
    assert InMemoryStore().get_endpoint("dns.example").active_generation == 0


def test_set_endpoint_is_unconditional():
    s = InMemoryStore()
    s.set_endpoint("dns.example", 5)
    s.set_endpoint("dns.example", 2)  # goes backwards: the buggy behaviour we model
    assert s.get_endpoint("dns.example").active_generation == 2
