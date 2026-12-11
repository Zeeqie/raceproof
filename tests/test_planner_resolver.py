from raceproof.in_memory import InMemoryStore
from raceproof.planner import Planner
from raceproof.resolver import resolve

EP = "dns.example"


def test_planner_generations_start_at_one_and_increase():
    s = InMemoryStore()
    p = Planner(s)
    assert p.publish(["10.0.0.1"]).generation == 1
    assert p.publish(["10.0.0.2"]).generation == 2
    assert s.list_generations() == [1, 2]


def test_planner_stores_ips_as_tuple():
    s = InMemoryStore()
    plan = Planner(s).publish(["10.0.0.1", "10.0.0.2"])
    assert plan.ips == ("10.0.0.1", "10.0.0.2")
    assert s.get_plan(1) == plan


def test_planner_never_reuses_a_deleted_generation():
    s = InMemoryStore()
    p = Planner(s)
    p.publish(["10.0.0.1"])
    p.publish(["10.0.0.2"])
    s.delete_plan(2)
    assert p.publish(["10.0.0.3"]).generation == 3


def test_planner_continues_after_existing_plans():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    assert Planner(s).publish(["10.0.0.2"]).generation == 2


def test_resolve_never_applied_is_empty():
    assert resolve(InMemoryStore(), EP) == ()


def test_resolve_returns_active_plan_ips():
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    s.set_endpoint(EP, 1)
    assert resolve(s, EP) == ("10.0.0.1",)


def test_resolve_after_active_plan_deleted_is_empty():
    # The outage: endpoint points at generation 1, but plan 1 is gone.
    s = InMemoryStore()
    Planner(s).publish(["10.0.0.1"])
    s.set_endpoint(EP, 1)
    s.delete_plan(1)
    assert resolve(s, EP) == ()
