from django.test import TestCase, Client
from django.contrib.auth import get_user_model


class TestDbSessions(TestCase):
    def test_anonymous_can_read_general_messages(self):
        from django.apps import apps
        ChatSession = apps.get_model('app', 'ChatSession')
        ChatMessage = apps.get_model('app', 'ChatMessage')

        User = get_user_model()
        u = User.objects.create_user(username="tester", password="password")
        s = ChatSession.objects.create(user=u, title="owned session")

        m = ChatMessage.objects.create(session=s, role=ChatMessage.Role.USER, text="hello", metrics={"councilType": "general"})

        c = Client()
        res = c.get(f"/api/db/sessions/{s.id}/messages/?councilType=general")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("messages", data)
        self.assertTrue(any(str(m.id) == msg.get("id") for msg in data.get("messages", [])) or any(msg.get("text") == "hello" for msg in data.get("messages", [])))

    def test_anonymous_cannot_read_non_general_messages(self):
        from django.apps import apps
        ChatSession = apps.get_model('app', 'ChatSession')
        ChatMessage = apps.get_model('app', 'ChatMessage')

        User = get_user_model()
        u = User.objects.create_user(username="tester2", password="password")
        s = ChatSession.objects.create(user=u, title="owned session2")

        m = ChatMessage.objects.create(session=s, role=ChatMessage.Role.USER, text="secret", metrics={"councilType": "math"})

        c = Client()
        res = c.get(f"/api/db/sessions/{s.id}/messages/?councilType=math")
        self.assertEqual(res.status_code, 403)

    def test_owner_can_read_messages(self):
        from django.apps import apps
        ChatSession = apps.get_model('app', 'ChatSession')
        ChatMessage = apps.get_model('app', 'ChatMessage')

        User = get_user_model()
        u = User.objects.create_user(username="owner", password="password")
        s = ChatSession.objects.create(user=u, title="owner session")

        m = ChatMessage.objects.create(session=s, role=ChatMessage.Role.USER, text="owner-msg", metrics={"councilType": "general"})

        c = Client()
        # Log in the user
        c.login(username="owner", password="password")
        res = c.get(f"/api/db/sessions/{s.id}/messages/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(any(msg.get("text") == "owner-msg" for msg in data.get("messages", [])))
