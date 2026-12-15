from fastapi.testclient import TestClient


def test_signup_creates_profile_and_profile_post_completes_it(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "new.patient@example.com", "password": "Str0ngPass!", "full_name": "Asha"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    me = client.get("/api/v1/patients/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["first_name"] == "Asha"

    done = client.post(
        "/api/v1/patients",
        headers=headers,
        json={"first_name": "Asha", "last_name": "Verma", "phone": "+91 90000 00000"},
    )
    assert done.status_code == 201
    assert done.json()["id"] == me.json()["id"]
    assert client.get("/api/v1/patients/me", headers=headers).json()["last_name"] == "Verma"
