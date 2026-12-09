# %% [markdown]
# ## Prepare the environment
# Every class in `utils.standalone` with a `lib_demo_params` list is a demo. The menu is built by reading
# the source files, so nothing is imported until you pick one: a module whose optional packages are
# missing only fails on its own entry. In Jupyter the demo is a widget UI, in a terminal a text menu.
# %%
import ast
from importlib import import_module
from importlib.util import find_spec
from inspect import Parameter, signature
from pathlib import Path
from pkgutil import iter_modules

from utils import *

utils = UtilityFunctions()
if utils.in_ipython():
	utils.ipython_auto_reload_modules()


DEMO_PACKAGE = "utils.standalone"


def has_lib_demo_params(class_node):
	"""True if the class body assigns lib_demo_params."""
	for node in class_node.body:
		if isinstance(node, ast.Assign):
			targets = node.targets
		elif isinstance(node, ast.AnnAssign):
			targets = [node.target]
		else:
			continue
		if any(isinstance(target, ast.Name) and target.id == "lib_demo_params" for target in targets):
			return True
	return False


def discover_demo_targets(package_name=DEMO_PACKAGE):
	"""Every public class in `package_name` whose body assigns lib_demo_params, by module then class name.

	Found by parsing the source files: no module is imported.
	"""
	package_dirs = find_spec(package_name).submodule_search_locations
	demo_targets = []
	for module_info in sorted(iter_modules(package_dirs), key=lambda item: item.name):
		source = Path(module_info.module_finder.path, f"{module_info.name}.py")
		if module_info.ispkg or not source.is_file():
			continue
		tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
		class_names = sorted(
			node.name
			for node in tree.body
			if isinstance(node, ast.ClassDef) and not node.name.startswith("_") and has_lib_demo_params(node)
		)
		for class_name in class_names:
			demo_targets.append(
				{
					"key": str(len(demo_targets) + 1),
					"name": f"{module_info.name}.{class_name}",
					"module": f"{package_name}.{module_info.name}",
					"class_name": class_name,
				}
			)
	return demo_targets


def build_demo_instance(class_type):
	parameters = signature(class_type).parameters.values()
	required_parameters = [
		parameter
		for parameter in parameters
		if parameter.default is Parameter.empty
		and parameter.kind in (
			Parameter.POSITIONAL_ONLY,
			Parameter.POSITIONAL_OR_KEYWORD,
			Parameter.KEYWORD_ONLY,
		)
	]
	if required_parameters:
		required_names = ", ".join(parameter.name for parameter in required_parameters)
		raise TypeError(f"requires constructor args: {required_names}")
	return class_type()


def load_demo_instance(target):
	"""Import the target's module and create its class. Returns (instance, None), or (None, reason) on failure."""
	try:
		class_type = getattr(import_module(target["module"]), target["class_name"])
		return build_demo_instance(class_type), None
	except KeyboardInterrupt:
		raise
	except SystemExit:
		# utils.exit_if_module_missing() exits after printing which package is missing
		return None, "a required package is missing (see the message above)"
	except BaseException as exc:
		return None, f"{type(exc).__name__}: {exc}"


def print_demo_targets(demo_targets):
	print("Select a utils demo target:\n")
	if demo_targets:
		utils.show_demo_menu(
			[{"key": item["key"], "name": item["name"]} for item in demo_targets],
			max_columns=1,
			max_width=120,
		)
	else:
		print(f"No class with lib_demo_params was found in {DEMO_PACKAGE}.\n")


# %% [markdown]
# ## Select a module and run its demo
# %%
demo_targets = discover_demo_targets()
print_demo_targets(demo_targets)

selection = input("Enter selection: ").strip()
selected_target = next((item for item in demo_targets if item["key"] == selection), None)

if selected_target is None:
	print("Unknown selection.")
else:
	print(f"Running demo for {selected_target['name']}")
	demo_instance, error = load_demo_instance(selected_target)
	if error:
		print(f"Cannot run the {selected_target['name']} demo: {error}")
	elif utils.in_ipython():
		# GUI path (IPython/Jupyter): build widget and display it as the cell output.
		from utils.standalone.widget_utils import build_lib_demo_widget
		from IPython.display import display
		output = build_lib_demo_widget(
			demo_instance,
			demo_instance.lib_demo_params,
			title=selected_target["name"],
		)
		display(output)
	else:
		output = utils.demo(demo_instance)
