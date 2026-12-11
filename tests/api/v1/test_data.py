from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.api_key import ApiKey
from app.models.device import Device

MISSING_ID = "00000000-0000-0000-0000-000000000000"


class TestData:
    def test_add_data(self, client: TestClient, device_key_headers: dict):
        """The request body is the reading itself, stored verbatim (no wrapper)."""
        payload = {"temperature": 25.5, "humidity": 40, "sensor": {"id": "a1"}}
        response = client.post(
            "/api/v1/data/", json=payload, headers=device_key_headers
        )
        assert response.status_code == 201
        data = response.json()
        assert data.get("status", "") == "ok"
        assert "id" in data

        stored = client.get(f"/api/v1/data/{data['id']}")
        assert stored.status_code == 200
        assert stored.json()["data"] == payload
        assert stored.json()["device_id"] == device_key_headers["X-Device-Id"]

    async def test_add_data_sets_last_used_at(
        self,
        client: TestClient,
        db_session: AsyncSession,
        device_key_headers: dict,
    ):
        """A successful post should record when the key was last used."""
        statement = select(ApiKey).where(
            ApiKey.device_id == UUID(device_key_headers["X-Device-Id"])
        )
        api_key = (await db_session.execute(statement)).scalars().one()
        assert api_key.last_used_at is None

        response = client.post(
            "/api/v1/data/", json={"temperature": 25.5}, headers=device_key_headers
        )
        assert response.status_code == 201

        await db_session.refresh(api_key)
        assert api_key.last_used_at is not None

    def test_add_data_invalid_device_id(
        self, client: TestClient, device_key_headers: dict
    ):
        """A malformed X-Device-Id should return 422."""
        headers = {**device_key_headers, "X-Device-Id": "not-a-uuid"}
        response = client.post(
            "/api/v1/data/", json={"temperature": 25.5}, headers=headers
        )
        assert response.status_code == 422

    def test_add_data_device_without_key(
        self,
        client: TestClient,
        device_key_headers: dict,
        default_devices: list[Device],
    ):
        """A valid key presented for a device that has no key should return 401."""
        headers = {**device_key_headers, "X-Device-Id": str(default_devices[1].id)}
        response = client.post(
            "/api/v1/data/", json={"temperature": 25.5}, headers=headers
        )
        assert response.status_code == 401

    def test_add_data_bad_key(self, client: TestClient, default_devices: list):
        """Adding data with an invalid API key should return 401."""
        data_headers: dict = {
            "X-API-Key": "00000000-0000-0000-0000-000000000000",
            "X-Device-Id": str(default_devices[0].id),
        }
        response = client.post(
            "/api/v1/data/",
            json={"temperature": 25.5},
            headers=data_headers,
        )
        assert response.status_code == 401

    def test_add_data_missing_headers(self, client: TestClient):
        """Posting data without auth headers should return 401."""
        response = client.post("/api/v1/data/", json={"temperature": 25.5})
        assert response.status_code == 401

    def test_add_data_with_revoked_key(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Posting data with a revoked API key should return 401."""
        create_response = client.post(
            f"/api/v1/keys/{default_devices[0].id}",
            headers=admin_headers,
        )
        raw_key = create_response.json().get("api_key")
        client.patch(
            f"/api/v1/keys/{default_devices[0].id}/revoke",
            headers=admin_headers,
        )
        response = client.post(
            "/api/v1/data/",
            json={"temperature": 25.5},
            headers={
                "X-API-Key": raw_key,
                "X-Device-Id": str(default_devices[0].id),
            },
        )
        assert response.status_code == 401

    def test_read_device_data(self, client: TestClient, device_with_data: Device):
        response = client.get(
            f"/api/v1/data/device/{device_with_data.id}",
        )
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 3

    def test_read_data_by_id(self, client: TestClient, device_with_data: Device):
        """Fetching a single data entry by ID should return 200 and the entry."""
        list_response = client.get(f"/api/v1/data/device/{device_with_data.id}")
        first_id = list_response.json()[0]["id"]

        response = client.get(f"/api/v1/data/{first_id}")
        assert response.status_code == 200
        assert response.json()["id"] == first_id

    def test_read_data_by_id_not_found(self, client: TestClient):
        """Fetching a non-existent data entry should return 404."""
        response = client.get(f"/api/v1/data/{MISSING_ID}")
        assert response.status_code == 404

    def test_data_list_pagination(self, client: TestClient, device_with_data: Device):
        """skip and limit should correctly page results."""
        all_response = client.get(f"/api/v1/data/device/{device_with_data.id}")
        all_ids = [entry["id"] for entry in all_response.json()]

        response = client.get(
            f"/api/v1/data/device/{device_with_data.id}",
            params={"skip": 1, "limit": 1},
        )
        assert response.status_code == 200
        page = response.json()
        assert len(page) == 1
        assert page[0]["id"] == all_ids[1]

    def test_data_list_order(self, client: TestClient, device_with_data: Device):
        """Entries are sorted by created_date: newest first by default, or oldest first."""
        url = f"/api/v1/data/device/{device_with_data.id}"
        oldest_first = [22.5, 30.1, 20.1]  # fixture insertion / timestamp order

        def temperatures(params: dict) -> list[float]:
            response = client.get(url, params=params)
            assert response.status_code == 200
            return [entry["data"]["temperature"] for entry in response.json()]

        assert temperatures({"order": "asc"}) == oldest_first
        assert temperatures({"order": "desc"}) == oldest_first[::-1]
        assert temperatures({}) == oldest_first[::-1]

    def test_delete_data(
        self, client: TestClient, admin_headers: dict, device_with_data: Device
    ):
        """Deleting a data entry should return 204 and remove only that entry."""
        url = f"/api/v1/data/device/{device_with_data.id}"
        data_id = client.get(url).json()[0]["id"]

        response = client.delete(f"/api/v1/data/{data_id}", headers=admin_headers)
        assert response.status_code == 204

        assert client.get(f"/api/v1/data/{data_id}").status_code == 404
        assert len(client.get(url).json()) == 2

    def test_delete_data_not_found(self, client: TestClient, admin_headers: dict):
        """Deleting a non-existent data entry should return 404."""
        response = client.delete(f"/api/v1/data/{MISSING_ID}", headers=admin_headers)
        assert response.status_code == 404

    def test_delete_data_non_admin(self, client: TestClient, device_with_data: Device):
        """Deleting a data entry without admin credentials should return 403."""
        url = f"/api/v1/data/device/{device_with_data.id}"
        data_id = client.get(url).json()[0]["id"]

        response = client.delete(f"/api/v1/data/{data_id}")
        assert response.status_code == 403
        assert client.get(f"/api/v1/data/{data_id}").status_code == 200
