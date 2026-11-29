# =====================================================================
# File: accounts/tests.py
# Purpose: Automatic tests for the accounts app (register, log in,
#          log out, profile, change password). Run them with:
#              python manage.py test accounts
#          Each test starts with an empty database, so tests never
#          disturb your real accounts.
# Contains:
#   - SignalTests:         every new user gets a Profile automatically
#   - SplitFullNameTests:  "Alex Morgan Lee" -> first / last name
#   - LandingTests:        home page for visitors vs logged-in users
#   - RegisterTests:       sign-up success and every kind of bad input
#   - LoginTests:          log in, wrong password, remember me, next=
#   - LogoutTests:         POST-only logout
#   - ProfileTests:        view and edit the profile
#   - PasswordChangeTests: change password while staying logged in
# =====================================================================

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

from .forms import RegisterForm, split_full_name

User = get_user_model()

STRONG_PASSWORD = "Str0ng!pass92x"


def make_user(email="alex@example.com", password=STRONG_PASSWORD, **extra):
    """Create a user the same way the Register form does (email = username)."""
    return User.objects.create_user(
        username=email, email=email, password=password,
        first_name=extra.pop("first_name", "Alex"),
        last_name=extra.pop("last_name", "Morgan"),
        **extra,
    )


def register_data(**overrides):
    data = {
        "full_name": "Alex Morgan",
        "email": "alex@example.com",
        "password1": STRONG_PASSWORD,
        "password2": STRONG_PASSWORD,
    }
    data.update(overrides)
    return data


def form_errors(response):
    """The form's errors, read from the view (independent of the HTML)."""
    return response.context["form"].errors


class SignalTests(TestCase):
    def test_new_user_gets_a_profile(self):
        user = make_user()
        self.assertTrue(hasattr(user, "profile"))
        self.assertEqual(user.profile.home_country, "")


class SplitFullNameTests(TestCase):
    def test_two_words(self):
        self.assertEqual(split_full_name("Alex Morgan"), ("Alex", "Morgan"))

    def test_many_words_go_to_last_name(self):
        self.assertEqual(split_full_name("Alex Morgan Lee"), ("Alex", "Morgan Lee"))

    def test_one_word_and_empty(self):
        self.assertEqual(split_full_name("Alex"), ("Alex", ""))
        self.assertEqual(split_full_name("   "), ("", ""))


class LandingTests(TestCase):
    def test_visitor_sees_the_landing_page(self):
        response = self.client.get(reverse("accounts:landing"))
        self.assertEqual(response.status_code, 200)

    def test_logged_in_user_is_sent_to_trips(self):
        self.client.force_login(make_user())
        response = self.client.get(reverse("accounts:landing"))
        self.assertRedirects(
            response, resolve_url(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False
        )


class RegisterTests(TestCase):
    url = "/accounts/register/"

    def test_page_loads(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_successful_signup_creates_user_profile_and_logs_in(self):
        response = self.client.post(self.url, register_data())
        self.assertRedirects(
            response, resolve_url(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False
        )
        user = User.objects.get(username="alex@example.com")
        self.assertEqual((user.first_name, user.last_name), ("Alex", "Morgan"))
        self.assertTrue(hasattr(user, "profile"))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertTrue(user.check_password(STRONG_PASSWORD))

    def test_welcome_message_is_shown(self):
        response = self.client.post(self.url, register_data())
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Welcome to Travel Planner, Alex!", texts)

    def test_email_is_saved_in_lower_case_and_trimmed(self):
        self.client.post(self.url, register_data(email="  New@Example.COM "))
        self.assertTrue(User.objects.filter(username="new@example.com").exists())

    def test_name_spaces_are_cleaned(self):
        self.client.post(self.url, register_data(full_name="  Alex    Morgan  "))
        user = User.objects.get(username="alex@example.com")
        self.assertEqual(user.get_full_name(), "Alex Morgan")

    def test_empty_form_shows_required_errors(self):
        response = self.client.post(self.url, {})
        self.assertEqual(
            set(form_errors(response)), {"full_name", "email", "password1", "password2"}
        )
        self.assertEqual(User.objects.count(), 0)

    def test_invalid_email(self):
        response = self.client.post(self.url, register_data(email="alex@"))
        self.assertIn("email", form_errors(response))

    def test_passwords_must_match(self):
        response = self.client.post(self.url, register_data(password2="Different!pass1"))
        self.assertEqual(
            form_errors(response)["password2"], ["The two passwords do not match."]
        )
        self.assertEqual(User.objects.count(), 0)

    def test_weak_passwords_are_rejected(self):
        for weak in ("abc12", "password123", "84739201765"):
            with self.subTest(password=weak):
                response = self.client.post(
                    self.url, register_data(password1=weak, password2=weak)
                )
                self.assertIn("password1", form_errors(response))
        self.assertEqual(User.objects.count(), 0)

    def test_password_too_similar_to_email_is_rejected(self):
        response = self.client.post(
            self.url,
            register_data(email="alexmorgan@example.com",
                          password1="alexmorgan1", password2="alexmorgan1"),
        )
        self.assertIn("password1", form_errors(response))

    def test_duplicate_email_is_rejected_ignoring_capitals(self):
        make_user("alex@example.com")
        for email in ("alex@example.com", "ALEX@EXAMPLE.COM"):
            with self.subTest(email=email):
                response = self.client.post(self.url, register_data(email=email))
                self.assertEqual(
                    form_errors(response)["email"],
                    ["An account with this email already exists."],
                )
        self.assertEqual(User.objects.count(), 1)

    def test_two_signups_at_the_same_moment_do_not_crash(self):
        """Double-click: the form check passes twice, the database stops the 2nd."""
        make_user("alex@example.com")
        # Pretend the duplicate check ran too early (before the 1st saved).
        with mock.patch.object(
            RegisterForm, "clean_email",
            lambda self: self.cleaned_data["email"].strip().lower(),
        ):
            response = self.client.post(self.url, register_data())
        self.assertEqual(response.status_code, 200)  # friendly error, not a 500
        self.assertEqual(
            form_errors(response)["email"], ["An account with this email already exists."]
        )
        self.assertEqual(User.objects.filter(username="alex@example.com").count(), 1)

    def test_logged_in_user_cannot_open_register(self):
        self.client.force_login(make_user())
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)


class LoginTests(TestCase):
    url = "/accounts/login/"

    def setUp(self):
        self.user = make_user("alex@example.com")

    def login(self, **overrides):
        data = {"username": "alex@example.com", "password": STRONG_PASSWORD}
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_page_loads(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_correct_login_redirects_to_trips(self):
        response = self.login()
        self.assertRedirects(
            response, resolve_url(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False
        )
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_email_capitals_do_not_matter(self):
        response = self.login(username="ALEX@Example.com")
        self.assertEqual(response.status_code, 302)

    def test_wrong_password(self):
        response = self.login(password="wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            form_errors(response)["__all__"], ["Incorrect email or password."]
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unknown_email_gives_the_same_message(self):
        response = self.login(username="nobody@example.com")
        self.assertEqual(
            form_errors(response)["__all__"], ["Incorrect email or password."]
        )

    def test_inactive_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_empty_form(self):
        response = self.client.post(self.url, {})
        self.assertEqual(set(form_errors(response)), {"username", "password"})

    def test_remember_me_keeps_login_for_14_days(self):
        self.login(remember_me="on")
        self.assertEqual(self.client.session.get_expiry_age(), 60 * 60 * 24 * 14)

    def test_without_remember_me_login_ends_with_the_browser(self):
        self.login()
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_next_parameter_sends_you_back_to_the_page_you_wanted(self):
        response = self.login(next="/accounts/profile/")
        self.assertRedirects(response, "/accounts/profile/", fetch_redirect_response=False)

    def test_next_parameter_to_another_website_is_ignored(self):
        response = self.login(next="https://evil.example.com/")
        self.assertRedirects(
            response, resolve_url(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False
        )

    def test_success_message(self):
        response = self.login()
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Welcome back!", texts)

    def test_logged_in_user_skips_the_login_page(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 302)


class LogoutTests(TestCase):
    url = "/accounts/logout/"

    def test_post_logs_out_and_goes_to_login(self):
        self.client.force_login(make_user())
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_message(self):
        self.client.force_login(make_user())
        response = self.client.post(self.url)
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("You have been logged out.", texts)

    def test_get_is_not_allowed(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)  # still logged in


class ProfileTests(TestCase):
    url = "/accounts/profile/"

    def setUp(self):
        self.user = make_user("alex@example.com")

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_form_is_prefilled_with_saved_details(self):
        self.user.profile.home_country = "Japan"
        self.user.profile.save()
        self.client.force_login(self.user)
        form = self.client.get(self.url).context["form"]
        self.assertEqual(form.initial["full_name"], "Alex Morgan")
        self.assertEqual(form.initial["home_country"], "Japan")

    def test_update_saves_name_country_and_bio(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.url, {"full_name": "Sam Lee Jr", "home_country": "Norway", "bio": "Hiker"}
        )
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name), ("Sam", "Lee Jr"))
        self.assertEqual(self.user.profile.home_country, "Norway")
        self.assertEqual(self.user.profile.bio, "Hiker")

    def test_name_is_required(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"full_name": "", "home_country": "", "bio": ""})
        self.assertIn("full_name", form_errors(response))

    def test_email_cannot_be_changed_here(self):
        self.client.force_login(self.user)
        self.client.post(
            self.url,
            {"full_name": "Alex Morgan", "email": "hacker@example.com", "username": "hacker"},
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "alex@example.com")
        self.assertEqual(self.user.username, "alex@example.com")

    def test_bio_is_limited_to_500_characters(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"full_name": "Alex", "bio": "x" * 501})
        self.assertIn("bio", form_errors(response))


class PasswordChangeTests(TestCase):
    url = "/accounts/password/"
    new_password = "Newer!pass8831"

    def setUp(self):
        self.user = make_user("alex@example.com")

    def change(self, **overrides):
        data = {
            "old_password": STRONG_PASSWORD,
            "new_password1": self.new_password,
            "new_password2": self.new_password,
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_success_changes_password_and_keeps_you_logged_in(self):
        self.client.force_login(self.user)
        response = self.change()
        self.assertRedirects(
            response, reverse("accounts:profile"), fetch_redirect_response=False
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertEqual(self.client.get("/accounts/profile/").status_code, 200)  # still in

    def test_wrong_current_password(self):
        self.client.force_login(self.user)
        response = self.change(old_password="wrong")
        self.assertIn("old_password", form_errors(response))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(STRONG_PASSWORD))

    def test_new_passwords_must_match(self):
        self.client.force_login(self.user)
        response = self.change(new_password2="Different!pass1")
        self.assertIn("new_password2", form_errors(response))

    def test_weak_new_password_is_rejected(self):
        self.client.force_login(self.user)
        response = self.change(new_password1="12345678", new_password2="12345678")
        self.assertIn("new_password2", form_errors(response))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(STRONG_PASSWORD))