import os

from ..utilities import UtilityFunctions

utils = UtilityFunctions()


class ImageUtils:
    def __init__(self):
        # Checked at construction, not import, so importing this module doesn't need Pillow.
        utils.exit_if_module_missing('Pillow')
        from PIL import Image
        self._Image = Image

    def make_gif(self, directory_path: str, duration: int = 100) -> str:
        """Make an animated GIF from the .jpg / .png files (any case) in directory_path, in name order.

        duration: ms per frame. The GIF loops forever and is saved as animated.gif in the same folder
        (overwritten). Returns its path; ValueError if the folder has no .jpg / .png files.
        """
        image_files = sorted(os.path.join(directory_path, f) for f in os.listdir(directory_path)
                             if f.lower().endswith(('.jpg', '.png')))
        if not image_files:
            raise ValueError(f'No .jpg or .png files in {directory_path}')
        images = [self._Image.open(f) for f in image_files]
        gif_path = os.path.join(directory_path, 'animated.gif')
        try:
            images[0].save(gif_path, save_all=True, append_images=images[1:], duration=duration, loop=0)
        finally:
            for image in images:
                image.close()
        print(f'{len(images)} frames, {duration} ms each -> {gif_path}')
        return gif_path

    lib_demo_params = [
        {'key': 'a', 'name': 'Make GIF', 'function': 'make_gif', 'inputs': [
            {'label': 'Directory', 'name': 'directory_path', 'type': str, 'default': '', 'width': '250px'},
            {'label': 'Frame (ms)', 'name': 'duration', 'type': int, 'default': 100, 'width': '60px'},
        ]},
    ]
