"""Module 4 (Knowledge Base & Vector DB): FR-KB-01..05, UC-04, BR-4."""
import pytest


def test_seeded_knowledge_base_and_index(client, admin_headers):
    r = client.get("/api/admin/kb", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert len(body["entries"]) >= 20
    assert body["index"]["entries_indexed"] == len(body["entries"])
    assert body["index"]["backend"] == "local"
    assert "Orders & Shipping" in body["categories"]


@pytest.mark.parametrize("query,expected_fragment", [
    ("where is my parcel", "track my order"),
    ("when will I get my money back", "refund take"),
    ("I can't remember my login password", "reset my password"),
    ("I got billed two times", "charged twice"),
    ("do you deliver to other countries", "ship internationally"),
    ("what time are your agents available", "support hours"),
])
def test_semantic_retrieval(client, admin_headers, query, expected_fragment):
    r = client.post("/api/admin/kb/search-test", json={"query": query}, headers=admin_headers)
    assert r.status_code == 200
    top = r.json()["results"][0]
    assert expected_fragment in top["question"].lower(), r.json()["results"]
    assert top["score"] >= r.json()["threshold"]


def test_kb_requires_admin(client):
    assert client.get("/api/admin/kb").status_code == 401
    assert client.post("/api/admin/kb", json={}).status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert client.get("/api/admin/kb", headers=bad).status_code == 401


def test_create_validation_highlights_fields(client, admin_headers):
    r = client.post("/api/admin/kb", json={"question": "", "answer": "short", "category": ""}, headers=admin_headers)
    assert r.status_code == 422
    errors = r.json()["errors"]
    assert set(errors) == {"question", "answer", "category"}


def test_crud_cycle_updates_retrieval(client, admin_headers):
    entry = {
        "question": "Do you offer gift wrapping?",
        "answer": "Yes, gift wrapping is available at checkout for 2 dollars per item, with a personal message card.",
        "category": "Products & Store",
        "keywords": "gift wrap, present, wrapping paper",
    }
    r = client.post("/api/admin/kb", json=entry, headers=admin_headers)
    assert r.status_code == 201
    created = r.json()
    assert created["status"] == "active" and created["quality"] == "good" and created["updated_at"]

    # New entry is immediately retrievable (index rebuilt after save)
    top = client.post("/api/admin/kb/search-test", json={"query": "can you wrap my present"}, headers=admin_headers).json()["results"][0]
    assert top["id"] == created["id"]

    # Update: quality + status tracking (FR-KB-05)
    r = client.put(f"/api/admin/kb/{created['id']}", json={"quality": "needs_review", "status": "draft"}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["quality"] == "needs_review"
    # Draft entries are not used for retrieval
    results = client.post("/api/admin/kb/search-test", json={"query": "can you wrap my present"}, headers=admin_headers).json()["results"]
    assert all(x["id"] != created["id"] for x in results)

    # Search / filter (FR-KB-02, FR-ADM-04)
    found = client.get("/api/admin/kb", params={"search": "gift wrapping"}, headers=admin_headers).json()["entries"]
    assert [e["id"] for e in found] == [created["id"]]
    assert client.get("/api/admin/kb", params={"status": "draft"}, headers=admin_headers).json()["entries"][0]["id"] == created["id"]

    # Delete
    assert client.delete(f"/api/admin/kb/{created['id']}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/admin/kb/{created['id']}", headers=admin_headers).status_code == 404
    assert client.delete(f"/api/admin/kb/{created['id']}", headers=admin_headers).status_code == 404


def test_invalid_status_rejected(client, admin_headers):
    r = client.put("/api/admin/kb/1", json={"status": "published"}, headers=admin_headers)
    assert r.status_code == 422 and "status" in r.json()["errors"]
