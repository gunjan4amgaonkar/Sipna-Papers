

def test_admin_sign_in_still_works_when_the_attempt_counter_cannot_be_read(tmp_path, monkeypatch):
    import re
    import store as _store
    import config as _config
    monkeypatch.setattr(_config.Config, "ADMIN_PASSWORD", "pw123")      # read when the app is built, so set it on the class
    from app import create_app
    import helpers
    _, path = helpers.temp_db(seed=False)
    app = create_app({"SQLITE_PATH": path, "SECRET_KEY": "s" * 40, "SEED_ON_START": False})
    client = app.test_client()
    page = client.get("/admin/login").get_data(as_text=True)
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)

    def broken(*a, **k):
        raise RuntimeError("database asleep")
    monkeypatch.setattr(_store, "count_events", broken)
    monkeypatch.setattr(_store, "log_event", broken)
    ok = client.post("/admin/login", data={"csrf": token, "password": "pw123"})
    assert ok.status_code == 302 and ok.headers["Location"].endswith("/admin")
    page = client.get("/admin/login").get_data(as_text=True)
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    wrong = client.post("/admin/login", data={"csrf": token, "password": "nope"})
    assert wrong.status_code == 200 and "Wrong password" in wrong.get_data(as_text=True)
