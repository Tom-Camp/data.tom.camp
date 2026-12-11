from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.api_key import ApiKey
from app.models.device import Device, DeviceData

# Device delete with children hits the ORM nulling device_id instead of letting the
# DB cascade run. strict=True turns the fix into an XPASS failure: drop the marker.
cascade_bug = pytest.mark.xfail(
    strict=True, reason="#74: deleting a device with data or an API key returns 409"
)


class TestDevice:
    def test_create_device(self, client: TestClient, admin_headers: dict):
        """Creating a device should return 201 and the device data."""
        payload = {
            "name": "Test Device",
            "description": "A device for testing",
        }
        response = client.post(
            "/api/v1/devices/",
            headers=admin_headers,
            json=payload,
        )
        assert response.status_code == 201
        data = response.json()
        assert data.get("name", "") == payload.get("name", "")
        assert data.get("description", "") == payload.get("description", "")

    def test_create_device_non_admin(self, client: TestClient):
        """Creating a device without admin credentials should return 403."""
        payload = {
            "name": "Test Device non-admin",
            "description": "A device for testing",
        }
        response = client.post(
            "/api/v1/devices/",
            json=payload,
        )
        assert response.status_code == 403

    def test_read_device_by_id(self, client: TestClient, default_devices: list[Device]):
        """Getting a device by ID should return 200 and the device data."""
        response = client.get(
            f"/api/v1/devices/{default_devices[0].id}",
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("name", "") == default_devices[0].name
        assert data.get("description", "") == default_devices[0].description
        assert data.get("notes", "") == default_devices[0].notes

    def test_update_device(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Updating a device should return 200 and the updated device data."""
        payload = {
            "name": "Updated Device Name",
            "description": "Updated description",
            "notes": {"updated": True},
        }
        response = client.put(
            f"/api/v1/devices/{default_devices[2].id}",
            headers=admin_headers,
            json=payload,
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("name", "") == payload.get("name", "")
        assert data.get("description", "") == payload.get("description", "")
        assert data.get("notes", {}) == payload.get("notes", {})

    def test_update_device_non_admin(
        self, client: TestClient, default_devices: list[Device]
    ):
        """Updating a device without admin credentials should return 403."""
        payload = {
            "name": "Updated Device Name",
            "description": "Updated description",
            "notes": {"updated": True},
        }
        response = client.put(
            f"/api/v1/devices/{default_devices[2].id}",
            json=payload,
        )
        assert response.status_code == 403

    def test_delete_device(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Deleting a device should return 204 and the device should no longer be retrievable."""
        response = client.delete(
            f"/api/v1/devices/{default_devices[1].id}",
            headers=admin_headers,
        )
        assert response.status_code == 204

        response = client.get(
            f"/api/v1/devices/{default_devices[1].id}",
            headers=admin_headers,
        )
        assert response.status_code == 404

    @cascade_bug
    async def test_delete_device_with_data(
        self,
        client: TestClient,
        admin_headers: dict,
        db_session: AsyncSession,
        device_with_data: Device,
    ):
        """Deleting a device should cascade to its data entries."""
        response = client.delete(
            f"/api/v1/devices/{device_with_data.id}", headers=admin_headers
        )
        assert response.status_code == 204

        statement = select(func.count()).where(
            DeviceData.device_id == device_with_data.id
        )
        assert (await db_session.execute(statement)).scalar_one() == 0

    @cascade_bug
    async def test_delete_device_with_api_key(
        self,
        client: TestClient,
        admin_headers: dict,
        db_session: AsyncSession,
        device_key_headers: dict,
    ):
        """Deleting a device should cascade to its API key."""
        device_id = device_key_headers["X-Device-Id"]
        response = client.delete(f"/api/v1/devices/{device_id}", headers=admin_headers)
        assert response.status_code == 204

        statement = select(func.count()).where(ApiKey.device_id == UUID(device_id))
        assert (await db_session.execute(statement)).scalar_one() == 0

    def test_delete_device_non_admin(
        self, client: TestClient, default_devices: list[Device]
    ):
        """Deleting a device without admin credentials should return 403."""
        response = client.delete(
            f"/api/v1/devices/{default_devices[1].id}",
        )
        assert response.status_code == 403

    def test_list_devices(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Listing devices should return the pre-populated default devices."""
        response = client.get("/api/v1/devices/", headers=admin_headers)
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 3

        device_names = [device.get("name", "") for device in data]
        assert "Test Device 2" in device_names

    def test_read_device_not_found(self, client: TestClient):
        """Getting a non-existent device should return 404."""
        uid = UUID("00000000-0000-0000-0000-000000000000")
        response = client.get(f"/api/v1/devices/{uid}")
        assert response.status_code == 404

    def test_create_duplicate_device(self, client: TestClient, admin_headers: dict):
        """Creating two devices with the same name should return 409."""
        payload = {"name": "Duplicate Device"}
        client.post("/api/v1/devices/", headers=admin_headers, json=payload)
        response = client.post("/api/v1/devices/", headers=admin_headers, json=payload)
        assert response.status_code == 409

    def test_update_device_duplicate_name(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Renaming a device to another device's name should return 409."""
        response = client.put(
            f"/api/v1/devices/{default_devices[0].id}",
            headers=admin_headers,
            json={"name": default_devices[1].name},
        )
        assert response.status_code == 409

    def test_wrong_admin_secret(self, client: TestClient):
        """A wrong admin secret, not just a missing one, should return 403."""
        response = client.post(
            "/api/v1/devices/",
            headers={"X-Admin-Secret": "not-the-admin-secret"},
            json={"name": "Wrong Secret Device"},
        )
        assert response.status_code == 403

    def test_update_device_empty_body(
        self, client: TestClient, admin_headers: dict, default_devices: list[Device]
    ):
        """Updating a device with an empty body should return 422."""
        response = client.put(
            f"/api/v1/devices/{default_devices[0].id}",
            headers=admin_headers,
            json={},
        )
        assert response.status_code == 422
