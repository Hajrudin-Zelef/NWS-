"""
Tests de securite pour CSRF.

Le jeton est derive de la session (HMAC) : stable et multi-usage. L'ancien
jeton a usage unique avec TTL 1 h cassait toutes les sauvegardes apres un
redemarrage ou deux mutations concurrentes.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes.auth import (
    _create_session,
    _sessions,
    generate_csrf_token,
    validate_csrf_token,
)


class TestCSRFTokenGeneration(unittest.TestCase):
    """Verifie la generation et validation des tokens CSRF."""

    def setUp(self):
        _sessions.clear()

    def test_generate_csrf_token_returns_string(self):
        session = _create_session()
        token = generate_csrf_token(session)
        self.assertIsInstance(token, str)
        self.assertGreater(len(token), 0)

    def test_validate_csrf_token_valid(self):
        session = _create_session()
        csrf = generate_csrf_token(session)
        self.assertTrue(validate_csrf_token(session, csrf))

    def test_validate_csrf_token_is_reusable(self):
        """Un meme jeton doit rester valide : plus de 403 apres une mutation."""
        session = _create_session()
        csrf = generate_csrf_token(session)
        self.assertTrue(validate_csrf_token(session, csrf))
        self.assertTrue(validate_csrf_token(session, csrf))

    def test_validate_csrf_token_stable_across_calls(self):
        session = _create_session()
        self.assertEqual(generate_csrf_token(session), generate_csrf_token(session))

    def test_validate_csrf_token_wrong_session(self):
        session1 = _create_session()
        session2 = _create_session()
        csrf = generate_csrf_token(session1)
        self.assertFalse(validate_csrf_token(session2, csrf))

    def test_validate_csrf_token_invalid(self):
        session = _create_session()
        self.assertFalse(validate_csrf_token(session, "fake_token"))
        self.assertFalse(validate_csrf_token("", "fake_token"))


class TestCSRFMiddlewareIntegration(unittest.TestCase):
    """Verifie que le middleware CSRF est present."""

    def test_login_returns_csrf_token(self):
        import inspect

        from routes.admin import login
        source = inspect.getsource(login)
        self.assertIn("generate_csrf_token", source)

    def test_csrf_token_in_response(self):
        import inspect

        from routes.admin import login
        source = inspect.getsource(login)
        self.assertIn("csrf_token", source)

    def test_middleware_checks_csrf_on_post(self):
        server_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "server.py"
        )
        with open(server_path) as f:
            source = f.read()
        self.assertIn("X-CSRF-Token", source)
        self.assertIn("validate_csrf_token", source)

    def test_login_excluded_from_csrf(self):
        import inspect

        from routes.admin import login
        source = inspect.getsource(login)
        self.assertNotIn("validate_csrf_token", source)


class TestCSRFConcurrency(unittest.TestCase):
    """Deux mutations consecutives doivent toutes deux reussir."""

    def setUp(self):
        _sessions.clear()

    def test_two_consecutive_mutations_both_succeed(self):
        session = _create_session()
        csrf1 = generate_csrf_token(session)
        self.assertTrue(validate_csrf_token(session, csrf1))
        csrf2 = generate_csrf_token(session)
        self.assertTrue(validate_csrf_token(session, csrf2))
        self.assertEqual(csrf1, csrf2)

    def test_middleware_returns_csrf_in_response_header(self):
        """Le header X-CSRF-Token reste emis pour les clients existants."""
        server_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "server.py"
        )
        with open(server_path) as f:
            source = f.read()
        self.assertIn('response.headers["X-CSRF-Token"]', source)
        self.assertIn("generate_csrf_token(session_token)", source)

    def test_middleware_rotates_only_on_mutating_admin(self):
        server_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "server.py"
        )
        with open(server_path) as f:
            source = f.read()
        self.assertIn('if path.startswith("/admin") and method in ("POST", "PUT", "DELETE")',
                       source)


class TestFrontendCSRF(unittest.TestCase):
    """Verifie que le frontend envoie le token CSRF."""

    def test_utils_js_sends_csrf_header(self):
        utils_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "admin", "utils.js"
        )
        with open(utils_path) as f:
            source = f.read()
        self.assertIn("X-CSRF-Token", source)

    def test_utils_js_reads_new_token_from_response(self):
        utils_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "admin", "utils.js"
        )
        with open(utils_path) as f:
            source = f.read()
        self.assertIn("res.headers.get('X-CSRF-Token')", source)
        self.assertIn("localStorage.setItem('csrf_token'", source)

    def test_utils_js_reads_csrf_from_storage(self):
        init_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "admin", "js", "init.js"
        )
        with open(init_path) as f:
            source = f.read()
        self.assertIn("csrf_token", source)


if __name__ == "__main__":
    unittest.main()
