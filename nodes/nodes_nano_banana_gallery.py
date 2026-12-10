import os
import folder_paths
from ..utils import tensor2pil


class ComflyLayerGallery:
    """Save an IMAGE batch and expose it to the frontend gallery widget."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "filename_prefix": ("STRING", {"default": "Comfly/Layers"}),
            }
        }

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("images",)
    FUNCTION = "save_and_preview"
    CATEGORY = "Comfly/Google"
    OUTPUT_NODE = True

    def save_and_preview(self, images, filename_prefix="Comfly/Layers"):
        pil_images = tensor2pil(images)
        if not pil_images:
            raise ValueError("No images were received by the Comfly layer gallery")

        output_dir = folder_paths.get_output_directory()
        width, height = pil_images[0].size
        full_output_folder, filename, counter, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix, output_dir, width, height
        )

        ui_images = []
        for index, image in enumerate(pil_images):
            image_filename = f"{filename}_{counter + index:05}_.png"
            image.save(os.path.join(full_output_folder, image_filename), format="PNG")
            ui_images.append({
                "filename": image_filename,
                "subfolder": subfolder.replace(os.sep, "/"),
                "type": "output",
            })

        return {
            "ui": {"images": ui_images},
            "result": (images,),
        }


NODE_CLASS_MAPPINGS = {"ComflyLayerGallery": ComflyLayerGallery}
NODE_DISPLAY_NAME_MAPPINGS = {"ComflyLayerGallery": "Comfly 图层预览 / 保存"}
