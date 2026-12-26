"""The report email checks the SMTP server's certificate before it sends
the SMTP password (plain starttls() would accept any certificate)."""
import ssl

import scripts.excel_report as excel_report


class FakeSMTP:
    last = None

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.starttls_kwargs = None
        self.logged_in_after_tls = None
        self.sent = []
        FakeSMTP.last = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, **kwargs):
        self.starttls_kwargs = kwargs

    def login(self, user, password):
        self.logged_in_after_tls = self.starttls_kwargs is not None

    def send_message(self, msg):
        self.sent.append(msg)


def test_starttls_verifies_the_certificate(monkeypatch, tmp_path):
    for key, value in {"REPORT_EMAIL_VIA": "smtp", "SMTP_HOST": "smtp.example.test", "SMTP_PORT": "587",
                       "SMTP_USER": "bot@example.test", "SMTP_PASS": "test-pass",
                       "REPORT_EMAIL_FROM": "bot@example.test"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(excel_report.smtplib, "SMTP", FakeSMTP)
    report = tmp_path / "runs.xlsx"
    report.write_bytes(b"not really a workbook")

    excel_report.email(report, [], ["team@example.test"], dry_run=False)

    fake = FakeSMTP.last
    ctx = fake.starttls_kwargs["context"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    assert fake.logged_in_after_tls and len(fake.sent) == 1
