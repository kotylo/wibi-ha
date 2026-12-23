"""Verify the bundled blueprints are well formed and installed safely."""

import asyncio
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import yaml

FOLDER = Path(__file__).parents[1] / "custom_components/wibi/blueprints"
BLUEPRINT = FOLDER / "message_assistant.yaml"


class Input(str):
    """A `!input` reference."""


class BlueprintLoader(yaml.SafeLoader):
    """Load blueprint YAML without Home Assistant."""


BlueprintLoader.add_constructor(
    "!input", lambda loader, node: Input(loader.construct_scalar(node))
)


def load_installer():
    names = ("homeassistant", "homeassistant.core", "wibi_test", "wibi_test.const")
    modules = {name: ModuleType(name) for name in names}
    for module in modules.values():
        module.__path__ = []
    modules["homeassistant.core"].HomeAssistant = object
    modules["wibi_test.const"].DOMAIN = "wibi"
    spec = spec_from_file_location(
        "wibi_test.blueprints", FOLDER / "__init__.py", submodule_search_locations=[]
    )
    installer = module_from_spec(spec)
    with patch.dict(sys.modules, {**modules, spec.name: installer}):
        spec.loader.exec_module(installer)
    return installer


def flat_inputs(inputs):
    """Return inputs by name, unwrapping sections."""
    result = {}
    for name, value in inputs.items():
        result.update(flat_inputs(value["input"]) if "input" in value else {name: value})
    return result


def used_inputs(node):
    if isinstance(node, Input):
        yield str(node)
    elif isinstance(node, dict):
        for value in node.values():
            yield from used_inputs(value)
    elif isinstance(node, list):
        for value in node:
            yield from used_inputs(value)


class BlueprintFileTests(unittest.TestCase):
    def setUp(self):
        self.document = yaml.load(BLUEPRINT.read_text("utf-8"), BlueprintLoader)
        self.inputs = flat_inputs(self.document["blueprint"]["input"])

    def test_every_input_is_used_and_defined(self):
        self.assertEqual(set(used_inputs(self.document)), set(self.inputs))

    def test_only_ai_and_telegram_are_required(self):
        required = {name for name, item in self.inputs.items() if "default" not in item}
        self.assertEqual(required, {"ai_task_entity", "telegram_chat"})

    def test_no_entity_or_chat_is_hard_coded(self):
        text = BLUEPRINT.read_text("utf-8")
        self.assertNotRegex(text, r"(entity_id|chat_id): (?!!input|\"\{\{)\S")


class BlueprintInstallTests(unittest.TestCase):
    def setUp(self):
        self.installer = load_installer()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name)
        self.target = self.config / "blueprints/automation/wibi/message_assistant.yaml"

        async def run(function, *args):
            return function(*args)

        self.hass = SimpleNamespace(
            config=SimpleNamespace(path=lambda *parts: str(self.config.joinpath(*parts))),
            async_add_executor_job=run,
            services=SimpleNamespace(
                has_service=Mock(return_value=True), async_call=AsyncMock()
            ),
        )

    def install(self):
        asyncio.run(self.installer.async_install_blueprints(self.hass))

    def test_installs_once(self):
        self.install()
        self.assertEqual(self.target.read_bytes(), BLUEPRINT.read_bytes())
        self.hass.services.async_call.assert_awaited_once_with("automation", "reload")
        self.install()
        self.hass.services.async_call.assert_awaited_once()

    def test_replaces_old_copy_and_keeps_other_blueprints(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_text("old", "utf-8")
        other = self.target.with_name("own.yaml")
        other.write_text("own", "utf-8")
        self.install()
        self.assertEqual(self.target.read_bytes(), BLUEPRINT.read_bytes())
        self.assertEqual(other.read_text("utf-8"), "own")

    def test_no_reload_before_automations_are_set_up(self):
        self.hass.services.has_service.return_value = False
        self.install()
        self.assertTrue(self.target.is_file())
        self.hass.services.async_call.assert_not_awaited()

    def test_unwritable_folder_does_not_stop_setup(self):
        (self.config / "blueprints").write_text("a file", "utf-8")
        with self.assertLogs(level="WARNING"):
            self.install()
        self.hass.services.async_call.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
