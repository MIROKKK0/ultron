"""Authorization tests for privileged ULTRON evolution dispatch."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("ULTRON_DB_PATH", str(Path(tempfile.gettempdir()) / "ultron-tests.sqlite3"))
os.environ.setdefault("ULTRON_API_TOKEN", "test-ultron-token")

from fastapi.testclient import TestClient
from backend.app import app

client = TestClient(app)
OWNER = {"Authorization": "Bearer test-ultron-token"}


class EvolutionAuthorizationTests(unittest.TestCase):
    def _register_owner_managed_installation(self):
        installation_id = "evolution-" + uuid.uuid4().hex
        response = client.post(
            "/installations/register",
            json={"installation_id": installation_id},
            headers=OWNER,
        )
        self.assertEqual(response.status_code, 200)
        auth = {
            "X-Installation-ID": installation_id,
            "X-Installation-Token": response.json()["installation_token"],
        }
        return installation_id, auth

    def test_public_self_registration_cannot_dispatch_evolution(self):
        installation_id = "public-evolution-" + uuid.uuid4().hex
        token = uuid.uuid4().hex + uuid.uuid4().hex
        registered = client.post(
            "/v2/installations/register",
            json={"installation_id": installation_id, "installation_token": token},
        )
        self.assertEqual(registered.status_code, 200)
        auth = {
            "X-Installation-ID": installation_id,
            "X-Installation-Token": token,
        }
        with patch("backend.app.dispatch_evolution_workflow") as dispatch:
            response = client.post(
                "/evolution/dispatch",
                json={"objective": "attempt public self-registration dispatch"},
                headers=auth,
            )
        self.assertEqual(response.status_code, 403)
        dispatch.assert_not_called()

    def test_new_installation_cannot_dispatch_evolution_by_default(self):
        installation_id, auth = self._register_owner_managed_installation()
        with patch("backend.app.dispatch_evolution_workflow") as dispatch:
            response = client.post(
                "/evolution/dispatch",
                json={"objective": "run a harmless test"},
                headers=auth,
            )
        self.assertEqual(response.status_code, 403)
        dispatch.assert_not_called()

    def test_owner_can_grant_and_revoke_evolution_permission(self):
        installation_id, auth = self._register_owner_managed_installation()
        denied = client.post(
            "/evolution/dispatch",
            json={"objective": "run a harmless test"},
            headers=auth,
        )
        self.assertEqual(denied.status_code, 403)

        granted = client.put(
            f"/installations/{installation_id}/evolution",
            json={"enabled": True},
            headers=OWNER,
        )
        self.assertEqual(granted.status_code, 200)
        self.assertTrue(granted.json()["evolution_enabled"])

        with patch(
            "backend.app.dispatch_evolution_workflow",
            return_value={"dispatched": True, "workflow": "recursive-evolution.yml"},
        ) as dispatch:
            allowed = client.post(
                "/evolution/dispatch",
                json={"objective": "run a harmless test"},
                headers=auth,
            )
        self.assertEqual(allowed.status_code, 200)
        self.assertTrue(allowed.json()["dispatched"])
        dispatch.assert_called_once_with("run a harmless test")

        revoked = client.put(
            f"/installations/{installation_id}/evolution",
            json={"enabled": False},
            headers=OWNER,
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertFalse(revoked.json()["evolution_enabled"])
        denied_again = client.post(
            "/evolution/dispatch",
            json={"objective": "run another harmless test"},
            headers=auth,
        )
        self.assertEqual(denied_again.status_code, 403)

    def test_installation_cannot_grant_itself_evolution_permission(self):
        installation_id, auth = self._register_owner_managed_installation()
        denied = client.put(
            f"/installations/{installation_id}/evolution",
            json={"enabled": True},
            headers=auth,
        )
        self.assertEqual(denied.status_code, 401)

    def test_revoked_installation_cannot_dispatch_even_if_permission_was_granted(self):
        installation_id, auth = self._register_owner_managed_installation()
        granted = client.put(
            f"/installations/{installation_id}/evolution",
            json={"enabled": True},
            headers=OWNER,
        )
        self.assertEqual(granted.status_code, 200)
        revoked = client.delete(f"/installations/{installation_id}", headers=OWNER)
        self.assertEqual(revoked.status_code, 200)
        denied = client.post(
            "/evolution/dispatch",
            json={"objective": "run a harmless test"},
            headers=auth,
        )
        self.assertEqual(denied.status_code, 401)


if __name__ == "__main__":
    unittest.main()
