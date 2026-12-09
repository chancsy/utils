# Coerce a single raw user value (from CLI or widget) according to an inp-dict spec.
# Returns the typed value, or None if the input is empty and allow_empty is set.
def resolve_demo_input(inp: dict, raw):
    options = inp.get('options')
    if options:
        # raw is already the chosen option value at this point (CLI resolves it before calling).
        return raw
    stripped = str(raw).strip() if raw is not None else ''
    if 'allow_empty' in inp and not stripped:
        return None
    input_type = inp.get('type', str)
    if input_type is str:
        return stripped if stripped else raw
    if input_type is bool:
        return stripped.lower() not in ('false', '0', 'no', '')
    try:
        return input_type(stripped)
    except (ValueError, TypeError):
        return raw


# Dispatch a lib_demo_params function call using pre-built kwargs.
# Handles both string method names and callables (lambdas).
def call_demo_function(instance, entry: dict, kwargs: dict):
    function_ref = entry['function']
    if callable(function_ref):
        return function_ref(instance, **kwargs) if kwargs else function_ref(instance)
    func = getattr(instance, function_ref)
    return func(**kwargs) if kwargs else func()


class UtilityDemoMixin:
    def show_demo_menu(self, menu_dict, max_columns=8, max_width=80):
        number_len = 4
        col_widths = []
        columns = []
        col_start = 0

        for i in range(max_columns):
            col_end = col_start + len(menu_dict) // max_columns + (1 if i < len(menu_dict) % max_columns else 0)
            col = menu_dict[col_start:col_end]
            col_width = max(len(entry['name']) for entry in col) + number_len if col else 0
            col_widths.append(col_width)
            columns.append(col)
            col_start = col_end

        total_width = sum(col_widths) + 2 * (max_columns - 1)

        while total_width > max_width and max_columns > 1:
            max_columns -= 1
            col_widths = []
            columns = []
            col_start = 0

            for i in range(max_columns):
                col_end = col_start + len(menu_dict) // max_columns + (1 if i < len(menu_dict) % max_columns else 0)
                col = menu_dict[col_start:col_end]
                col_width = max(len(entry['name']) for entry in col) + number_len if col else 0
                col_widths.append(col_width)
                columns.append(col)
                col_start = col_end

            total_width = sum(col_widths) + 2 * (max_columns - 1)

        max_rows = max(len(col) for col in columns)
        for row_idx in range(max_rows):
            row_entries = []
            for col_idx, col in enumerate(columns):
                if row_idx < len(col):
                    entry = col[row_idx]
                    row_entries.append(f"{entry['key']}. {entry['name']}".ljust(col_widths[col_idx]))
                else:
                    row_entries.append(''.ljust(col_widths[col_idx]))
            print('  '.join(row_entries).rstrip())
        print()

    def _run_lib_demo_params_entry(self, instance, entry: dict):
        """Prompt for each input defined in a lib_demo_params entry and call the function."""
        kwargs = {}
        for inp in entry.get('inputs', []):
            label   = inp.get('label', inp.get('name', inp['name']))
            name    = inp['name']
            default = inp.get('default')
            options = inp.get('options')
            if options:
                # Show numbered options list and let user pick by number or value.
                print(f'  {label}:')
                for i, opt in enumerate(options):
                    marker = ' *' if opt == default else ''
                    print(f'    {i+1}. {opt}{marker}')
                raw = input(f'  Choice (1-{len(options)}, default={default}): ').strip()
                if not raw and default is not None:
                    raw = default
                elif raw.isdigit() and 1 <= int(raw) <= len(options):
                    raw = options[int(raw) - 1]
                else:
                    raw = raw or default
            else:
                input_type = inp.get('type', str)
                allow_empty = inp.get('allow_empty', default is not None)
                raw = self.get_user_input(label, input_type, default, allow_empty=allow_empty)
                if raw is None and not inp.get('allow_empty'):
                    print('  Input cancelled.')
                    return None
            kwargs[name] = resolve_demo_input(inp, raw)

        return call_demo_function(instance, entry, kwargs)

    # Interactive CLI demo of a class from its lib_demo_params; returns the last result
    def demo(self, _class):
        if not hasattr(_class, 'lib_demo_params'):
            print('This class has no lib_demo_params.')
            return None
        menu = [{'key': e['key'], 'name': e['name']} for e in _class.lib_demo_params]
        last_result = None
        while True:
            self.show_demo_menu(menu)
            key = input('Enter demo number (q to quit): ').strip().lower()
            if key in ('q', 'quit', 'exit'):
                return last_result
            entry = next((e for e in _class.lib_demo_params if e['key'] == key), None)
            if entry is None:
                print('Unknown demo number entered.')
                continue
            last_result = self._run_lib_demo_params_entry(_class, entry)
            if last_result is not None:
                print(last_result)
