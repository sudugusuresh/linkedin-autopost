from types import SimpleNamespace

from autopost.config import load, mask
from autopost.secrets import EnvSecretStore, SSMSecretStore, make_store


def test_load_config_and_secrets(cfg):
    assert cfg.timezone == "Asia/Calcutta"
    assert cfg.llm.draft_model == "claude-opus-5-5"
    assert cfg.linkedin.version.isdigit() and len(cfg.linkedin.version) == 6
    assert cfg.image.width == 1080 and cfg.image.height == 1350
    assert cfg.post.default_visibility in ("CONNECTIONS", "PUBLIC")
    assert cfg.secrets.linkedin_person_urn == "urn:li:person:abc123"
    assert cfg.secrets.anthropic_api_key.get_secret_value().startswith("sk-ant")


def test_secrets_never_printed(cfg):
    text = repr(cfg) + str(cfg.secrets)
    assert "AQ-test-token" not in text
    assert "sk-ant-test" not in text


def test_mask():
    assert mask(None) == "<unset>"
    assert mask("") == "<empty>"
    assert mask("short") == "*****"
    masked = mask("AQabcdefghijklmnop")
    assert masked.startswith("AQab") and "ijklmnop" not in masked


def test_load_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOPOST_ENV", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    (tmp_path / "config.yaml").write_text("timezone: Asia/Calcutta\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TELEGRAM_CHAT_ID=777\n", encoding="utf-8")
    c = load(tmp_path / "config.yaml")
    assert c.env == "local"
    assert c.secrets.telegram_chat_id == "777"
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)


def test_make_store_switches_on_env(tmp_path, monkeypatch):
    assert isinstance(make_store("local", env_path=tmp_path / ".env"), EnvSecretStore)


def test_env_store_put_writes_file(tmp_path, monkeypatch):
    monkeypatch.delenv("LINKEDIN_PERSON_URN", raising=False)
    store = EnvSecretStore(tmp_path / ".env")
    store.put("linkedin_person_urn", "urn:li:person:x")
    assert "LINKEDIN_PERSON_URN=urn:li:person:x" in (tmp_path / ".env").read_text()
    assert store.get("linkedin_person_urn") == "urn:li:person:x"
    monkeypatch.delenv("LINKEDIN_PERSON_URN", raising=False)


class FakeSSM:
    class exceptions:  # noqa: N801
        class ParameterNotFound(Exception):
            pass

    def __init__(self):
        self.params = {}
        self.put_calls = []

    def get_parameter(self, Name, WithDecryption):  # noqa: N803
        if Name not in self.params:
            raise self.exceptions.ParameterNotFound()
        assert WithDecryption
        return {"Parameter": {"Name": Name, "Value": self.params[Name]}}

    def get_parameters(self, Names, WithDecryption):  # noqa: N803
        assert len(Names) <= 10
        return {"Parameters": [{"Name": n, "Value": self.params[n]}
                               for n in Names if n in self.params]}

    def put_parameter(self, Name, Value, Type, Overwrite):  # noqa: N803
        self.put_calls.append(SimpleNamespace(name=Name, type=Type, overwrite=Overwrite))
        self.params[Name] = Value


def test_ssm_store_roundtrip():
    ssm = FakeSSM()
    store = SSMSecretStore("/autopost", client=ssm)
    assert store.get("telegram_chat_id") is None
    store.put("telegram_chat_id", "42")
    assert ssm.put_calls[0].name == "/autopost/telegram_chat_id"
    assert ssm.put_calls[0].type == "SecureString"
    assert store.get("telegram_chat_id") == "42"
    keys = [f"k{i}" for i in range(12)] + ["telegram_chat_id"]
    many = store.get_many(keys)
    assert many["telegram_chat_id"] == "42" and many["k0"] is None
