TODOS = [
    {"text": "CLM-1001 Maya Patel, trip delay", "status": "done"},
    {"text": "CLM-1002 Omar Haddad, emergency medical", "status": "in_progress"},
]


def test_no_runs_yet(client):
    response = client.get("/api/runs/latest")
    assert response.status_code == 200
    assert response.json() is None


def test_a_run_from_start_to_finish(client):
    run = client.post("/api/runs", json={"cap": 5}).json()
    assert run["cap"] == 5
    assert run["todos"] == []
    assert run["summary"] is None
    assert run["started_at"]
    assert run["finished_at"] is None
    run_id = run["run_id"]
    updated = client.put(f"/api/runs/{run_id}/todos", json={"todos": TODOS}).json()
    assert updated["todos"] == TODOS
    assert client.get("/api/runs/latest").json()["todos"] == TODOS
    finished = client.post(
        f"/api/runs/{run_id}/finish", json={"summary": "Worked 2 claims."}
    ).json()
    assert finished["summary"] == "Worked 2 claims."
    assert finished["finished_at"]
    again = client.post(f"/api/runs/{run_id}/finish", json={"summary": "Again."})
    assert again.status_code == 409


def test_latest_is_the_newest_run(client):
    client.post("/api/runs", json={"cap": 5})
    newest = client.post("/api/runs", json={"cap": 2}).json()
    assert client.get("/api/runs/latest").json()["run_id"] == newest["run_id"]


def test_runs_refuse_bad_input(client):
    assert client.post("/api/runs", json={"cap": 0}).status_code == 422
    assert client.put("/api/runs/99/todos", json={"todos": []}).status_code == 404
    assert client.post("/api/runs/99/finish", json={"summary": "x"}).status_code == 404
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    bad = {"todos": [{"text": "CLM-1001", "status": "maybe"}]}
    assert client.put(f"/api/runs/{run_id}/todos", json=bad).status_code == 422
