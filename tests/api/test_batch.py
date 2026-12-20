"""The batched call: many widgets in one request, each answering as its own endpoint would."""
from tests.api.test_widgets import BODY, client, post  # noqa: F401  (client is a fixture)

HOME = ["/home/cards/sales", "/home/city-table", "/home/platform-table", "/home/charts/regions", "/home/insights"]


def batch(c, calls):
    return post(c, "/batch", {"calls": calls})


def test_batch_gives_the_same_answers_as_single_calls(client):  # noqa: F811
    r = batch(client, [{"path": p, "body": BODY} for p in HOME])
    assert r.status_code == 200
    got = r.get_json()["data"]["results"]
    for p, one in zip(HOME, got):
        assert one["ok"] is True
        assert one["data"] == post(client, p).get_json()["data"]


def test_one_bad_call_stays_in_its_own_answer(client):  # noqa: F811
    bad = dict(BODY, cities=["Nowhere"])
    r = batch(client, [{"path": "/home/cards/sales", "body": BODY},
                       {"path": "/home/cards/sales", "body": bad},
                       {"path": "/home/no-such-widget", "body": BODY},
                       {"path": "/home/city-table", "body": "not an object"}])
    assert r.status_code == 200
    res = r.get_json()["data"]["results"]
    assert res[0]["ok"] is True
    assert (res[1]["ok"], res[1]["status"], res[1]["error"]["code"]) == (False, 422, "BAD_FILTER")
    assert (res[2]["ok"], res[2]["status"]) == (False, 404)
    assert (res[3]["ok"], res[3]["status"]) == (False, 422)


def test_page_permission_is_checked_per_call(client):  # noqa: F811
    # viewer1 may open Home only (see the fixture)
    res = batch(client, [{"path": "/home/cards/sales", "body": BODY},
                         {"path": "/trends/sales/net_sales", "body": dict(BODY, grain="day")}]).get_json()["data"]["results"]
    assert res[0]["ok"] is True
    assert (res[1]["ok"], res[1]["status"]) == (False, 403)


def test_batch_carries_one_data_version(client):  # noqa: F811
    d = batch(client, [{"path": p, "body": BODY} for p in HOME]).get_json()
    assert d["data"]["data_version"] == d["data_version"]


def test_batch_size_and_shape_are_checked(client):  # noqa: F811
    assert batch(client, []).status_code == 422
    assert batch(client, [{"path": "/home/cards/sales", "body": BODY}] * 41).status_code == 422
    assert post(client, "/batch", {"nope": 1}).status_code == 422


def test_batch_needs_sign_in_and_the_anti_forgery_header(client):  # noqa: F811
    anon = client.application.test_client()
    assert anon.post("/api/v1/batch", json={"calls": [{"path": "/home/cards/sales", "body": BODY}]}).status_code == 401
    assert client.post("/api/v1/batch", json={"calls": [{"path": "/home/cards/sales", "body": BODY}]}).status_code == 403
