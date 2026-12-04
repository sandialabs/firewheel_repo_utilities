"""Tests for the utilities.nodejs model component object."""

import sys
import types
import importlib
from pathlib import Path
from unittest import mock

import pytest

SYMLINK_NODE_DIR = Path("/opt/node-v18.13.0-linux-x64")
PATH_UPDATE_NODE_DIR = Path("/usr/local/bin/node-v18.13.0-linux-x64")


def _load_nodejs_module(monkeypatch):
    linux = types.ModuleType("linux")
    linux_ubuntu = types.ModuleType("linux.ubuntu")
    firewheel = types.ModuleType("firewheel")
    control = types.ModuleType("firewheel.control")
    experiment_graph = types.ModuleType("firewheel.control.experiment_graph")

    class UbuntuHost:
        pass

    class require_class:  # noqa: N801
        def __init__(self, _required_class):
            pass

        def __call__(self, graph_object):
            return graph_object

    linux_ubuntu.UbuntuHost = UbuntuHost
    experiment_graph.require_class = require_class
    monkeypatch.setitem(sys.modules, "linux", linux)
    monkeypatch.setitem(sys.modules, "linux.ubuntu", linux_ubuntu)
    monkeypatch.setitem(sys.modules, "firewheel", firewheel)
    monkeypatch.setitem(sys.modules, "firewheel.control", control)
    monkeypatch.setitem(
        sys.modules, "firewheel.control.experiment_graph", experiment_graph
    )
    module_name = "firewheel_repo_utilities.nodejs_vm.model_component_objects"
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


@pytest.fixture
def make_vm(monkeypatch):
    """Build a ``NodeJSVM`` whose VM-scheduling methods are mocked."""
    module = _load_nodejs_module(monkeypatch)

    class MockedNodeJSVM(module.NodeJSVM):
        def __init__(self, **kwargs):
            self.unpack_tar = mock.MagicMock()
            self.run_executable = mock.MagicMock()
            super().__init__(**kwargs)

    return MockedNodeJSVM


def test_nodejs_symlink_install_exposes_paths_for_downstream_components(make_vm):
    vm = make_vm(node_version="18.13.0", symlink=True)

    assert vm.node_bin == SYMLINK_NODE_DIR / "bin"
    assert vm.node_lib == SYMLINK_NODE_DIR / "lib/node_modules"
    assert vm.bash_node_prefix == (
        f"PATH=$PATH:{SYMLINK_NODE_DIR}/bin "
        f"NODE_PATH={SYMLINK_NODE_DIR}/lib/node_modules"
    )
    vm.unpack_tar.assert_called_once_with(
        -100,
        "node-v18.13.0-linux-x64.tar.xz",
        options="-xf",
        directory=Path("/opt"),
        vm_resource=True,
    )
    for exe in ("node", "npm", "npx"):
        vm.run_executable.assert_any_call(
            -99, "ln", f"-sf {SYMLINK_NODE_DIR}/bin/{exe} /usr/local/bin/{exe}"
        )
    vm.run_executable.assert_any_call(
        -50, "npm", arguments=["config", "set", "offline=true"]
    )


def test_nodejs_path_update_install_exposes_paths_for_downstream_components(
    make_vm,
):
    vm = make_vm(node_version="18.13.0", symlink=False)

    assert vm.node_bin == PATH_UPDATE_NODE_DIR / "bin"
    assert vm.node_lib == PATH_UPDATE_NODE_DIR / "lib/node_modules"
    assert vm.bash_node_prefix == (
        f"PATH=$PATH:{PATH_UPDATE_NODE_DIR}/bin "
        f"NODE_PATH={PATH_UPDATE_NODE_DIR}/lib/node_modules"
    )
    vm.unpack_tar.assert_called_once_with(
        -100,
        "node-v18.13.0-linux-x64.tar.xz",
        options="-xf",
        directory=Path("/usr/local/bin"),
        vm_resource=True,
    )


def test_nodejs_preinstalled_does_not_install_or_expose_paths(make_vm):
    vm = make_vm(node_version=None)

    assert vm.node_specifier is None
    assert vm.node_archive is None
    assert vm.node_bin is None
    assert vm.node_lib is None
    assert vm.bash_node_prefix is None
    vm.unpack_tar.assert_not_called()


@pytest.mark.parametrize("node_dir", ["opt", Path("opt"), Path("./opt")])
def test_nodejs_symlink_install_rejects_relative_directory(make_vm, node_dir):
    vm = make_vm(node_version=None)
    # Simulate a versioned install so only the relative directory is at fault
    vm.node_specifier = "node-v18.13.0-linux-x64"
    vm.unpack_tar.reset_mock()
    vm.run_executable.reset_mock()

    with pytest.raises(ValueError, match="must be absolute"):
        vm._install_node_symlinked(node_dir)
    assert vm.node_bin is None
    assert vm.node_lib is None
    assert vm.bash_node_prefix is None
    vm.unpack_tar.assert_not_called()
    vm.run_executable.assert_not_called()


@pytest.mark.parametrize(
    ("vm_kwargs", "bundle_kwargs", "expected_directory", "expected_options"),
    [
        # Default destination: the symlinked installation's `node_lib`
        (
            {"node_version": "18.13.0", "symlink": True},
            {},
            SYMLINK_NODE_DIR / "lib/node_modules",
            "-x --strip-components=1 -f",
        ),
        # Default destination: the path-updated installation's `node_lib`
        (
            {"node_version": "18.13.0", "symlink": False},
            {},
            PATH_UPDATE_NODE_DIR / "lib/node_modules",
            "-x --strip-components=1 -f",
        ),
        # Falsy destinations fall back to `node_lib`
        (
            {"node_version": "18.13.0", "symlink": True},
            {"destination": ""},
            SYMLINK_NODE_DIR / "lib/node_modules",
            "-x --strip-components=1 -f",
        ),
        # Explicit destinations take precedence over `node_lib`
        (
            {"node_version": "18.13.0", "symlink": True},
            {"destination": "/srv/app/node_modules", "strip_components": 2},
            "/srv/app/node_modules",
            "-x --strip-components=2 -f",
        ),
        # Preinstalled Node.js requires an explicit destination
        (
            {"node_version": None},
            {"destination": "/usr/lib/node_modules"},
            "/usr/lib/node_modules",
            "-x --strip-components=1 -f",
        ),
    ],
)
def test_node_package_bundle_install(
    make_vm, vm_kwargs, bundle_kwargs, expected_directory, expected_options
):
    vm = make_vm(**vm_kwargs)
    vm.unpack_tar.reset_mock()

    vm.install_node_package_bundle(-63, "PLACEHOLDER.tgz", **bundle_kwargs)

    vm.unpack_tar.assert_called_once_with(
        -63,
        "PLACEHOLDER.tgz",
        options=expected_options,
        directory=expected_directory,
        vm_resource=True,
    )


@pytest.mark.parametrize("destination", [None, ""])
def test_node_package_bundle_install_requires_destination_when_preinstalled(
    make_vm, destination
):
    vm = make_vm(node_version=None)

    with pytest.raises(ValueError, match="destination is required"):
        vm.install_node_package_bundle(-63, "PLACEHOLDER.tgz", destination=destination)
    vm.unpack_tar.assert_not_called()
