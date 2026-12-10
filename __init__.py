from .comfly_config import Comfly_api_set
from .nodes.nodes_midjourney import *
from .nodes.nodes_kling import *
from .nodes.nodes_google import *
from .nodes.nodes_doubao import *
from .nodes.nodes_openai import *
from .nodes.nodes_flux import *
from .nodes.nodes_suno import *
from .nodes.nodes_vidu import *
from .nodes.nodes_qwen import *
from .nodes.nodes_MiniMax import *
from .nodes.nodes_seedream5 import Comfly_Seedream_5
from .nodes.nodes_gpt_image_26 import Comfly_gpt_image_26_official


NODE_CLASS_MAPPINGS = {
    "Comfly_api_set": Comfly_api_set,
    "Comfly_Mj": Comfly_Mj,
    "Comfly_upload": Comfly_upload,
    "Comfly_Mju": Comfly_Mju,
    "Comfly_Mjv": Comfly_Mjv,
    "Comfly_Mj_swap_face": Comfly_Mj_swap_face,
    "Comfly_kling_text2video": Comfly_kling_text2video,
    "Comfly_kling_image2video": Comfly_kling_image2video,
    "Comfly_kling_multi_image2video": Comfly_kling_multi_image2video,
    "Comfly_video_extend": Comfly_video_extend,
    "Comfly_lip_sync": Comfly_lip_sync,
    "ComflySeededit": ComflySeededit,
    "ComflyChatGPTApi": ComflyChatGPTApi,
    "Comfly_sora2": Comfly_sora2,
    "Comfly_sora2_new": Comfly_sora2_new,
    "Comfly_sora2_character": Comfly_sora2_character,
    "Comfly_gpt_image_2": Comfly_gpt_image_2,
    "Comfly_gpt_image_2_official": Comfly_gpt_image_2_official,
    "Comfly_gpt_image_25_official": Comfly_gpt_image_25_official,
    "Comfly_gpt_image_26_official": Comfly_gpt_image_26_official,
    "ComflyJimengApi": ComflyJimengApi,
    "Comfly_gpt_image_edit": Comfly_gpt_image_edit,
    "Comfly_gpt_image": Comfly_gpt_image,
    "ComflyJimengVideoApi": ComflyJimengVideoApi,
    "Comfly_Flux_Kontext_Edit": Comfly_Flux_Kontext_Edit,
    "Comfly_Flux_Kontext_bfl": Comfly_Flux_Kontext_bfl,
    "Comfly_Flux_2_Pro": Comfly_Flux_2_Pro,
    "Comfly_Flux_2_Flex": Comfly_Flux_2_Flex,
    "Comfly_Flux_2_Max": Comfly_Flux_2_Max,
    "ComflyGoogelVeo3": Comfly_Googel_Veo3,
    "ComflyNanoBanana": Comfly_nano_banana,
    "ComflyNanoBananaEdit": Comfly_nano_banana_edit,
    "ComflyNanoBanana2Edit": Comfly_nano_banana2_edit,
    "ComflyGeminiTextOnly": ComflyGeminiTextOnly,
    "Comfly_mj_video": Comfly_mj_video,
    "Comfly_mj_video_extend": Comfly_mj_video_extend,
    "Comfly_qwen_image": Comfly_qwen_image,
    "Comfly_qwen_image_edit": Comfly_qwen_image_edit,
    "Comfly_Z_image_turbo": Comfly_Z_image_turbo,
    "Comfly_Doubao_Seedream": Comfly_Doubao_Seedream,
    "Comfly_Doubao_Seedream_4": Comfly_Doubao_Seedream_4,
    "Comfly_Seedream_5": Comfly_Seedream_5,
    "Comfly_Doubao_Seededit": Comfly_Doubao_Seededit,
    "Comfly_Doubao_Seedance2_0": Comfly_Doubao_Seedance2_0,
    "Comfly_Doubao_Seedance2_0_AssetIdBundle": Comfly_Doubao_Seedance2_0_AssetIdBundle,
    "Comfly_Doubao_Seedance2_0_Asset": Comfly_Doubao_Seedance2_0_Asset,
    "Comfly_MiniMax_video": Comfly_MiniMax_video,
    "Comfly_suno_description": Comfly_suno_description,
    "Comfly_suno_lyrics": Comfly_suno_lyrics,
    "Comfly_suno_custom": Comfly_suno_custom,
    "Comfly_suno_upload": Comfly_suno_upload,
    "Comfly_suno_upload_extend": Comfly_suno_upload_extend,
    "Comfly_suno_cover": Comfly_suno_cover,
    "Comfly_vidu_img2video": Comfly_vidu_img2video,
    "Comfly_vidu_text2video": Comfly_vidu_text2video,
    "Comfly_vidu_ref2video": Comfly_vidu_ref2video,
    "Comfly_vidu_start-end2video": Comfly_vidu_start_end2video,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "Comfly_api_set": "Comfly API Settings",
    "Comfly_Mj": "Comfly_Mj",
    "Comfly_upload": "Comfly_upload",
    "Comfly_Mju": "Comfly_Mju",
    "Comfly_Mjv": "Comfly_Mjv",
    "Comfly_Mj_swap_face": "Comfly MJ Face Swap",
    "Comfly_kling_text2video": "Comfly_kling_text2video",
    "Comfly_kling_image2video": "Comfly_kling_image2video",
    "Comfly_kling_multi_image2video": "Comfly_kling_multi_image2video",
    "Comfly_video_extend": "Comfly_video_extend",
    "Comfly_lip_sync": "Comfly_lip_sync",
    "ComflySeededit": "Comfly Doubao SeedEdit2.0",
    "ComflyChatGPTApi": "Comfly ChatGPT Api",
    "Comfly_sora2": "Comfly_sora2",
    "Comfly_sora2_new": "Comfly Sora2 New",
    "Comfly_sora2_character": "Comfly Sora2 Character",
    "Comfly_gpt_image_2": "Comfly_gpt_image_2",
    "Comfly_gpt_image_2_official": "Comfly_gpt_image_2_official",
    "Comfly_gpt_image_25_official": "Comfly_gpt_image_25_official",
    "Comfly_gpt_image_26_official": "Comfly GPT Image 2.6 (Flare / Sunburst)",
    "ComflyJimengApi": "Comfly Jimeng API",
    "Comfly_gpt_image_edit": "Comfly_gpt_image_edit",
    "Comfly_gpt_image": "Comfly_gpt_image",
    "ComflyJimengVideoApi": "Comfly Jimeng Video API",
    "Comfly_Flux_Kontext_Edit": "Comfly_Flux_Kontext_Edit",
    "Comfly_Flux_Kontext_bfl": "Comfly_Flux_Kontext_bfl",
    "Comfly_Flux_2_Pro": "Comfly_Flux_2_Pro",
    "Comfly_Flux_2_Flex": "Comfly_Flux_2_Flex",
    "Comfly_Flux_2_Max": "Comfly_Flux_2_Max",
    "ComflyGoogelVeo3": "Comfly Google Veo3",
    "ComflyNanoBanana": "Comfly_nano_banana",
    "ComflyNanoBananaEdit": "Comfly_nano_banana_edit",
    "ComflyNanoBanana2Edit": "Comfly_nano_banana2_edit",
    "ComflyGeminiTextOnly": "ComflyGeminiTextOnly",
    "Comfly_Z_image_turbo": "Comfly_Z_image_turbo",
    "Comfly_mj_video": "Comfly MJ Video",
    "Comfly_mj_video_extend": "Comfly MJ Video Extend",
    "Comfly_qwen_image": "Comfly_qwen_image",
    "Comfly_qwen_image_edit": "Comfly_qwen_image_edit",
    "Comfly_Doubao_Seedream": "Comfly Doubao Seedream3.0",
    "Comfly_Doubao_Seedream_4": "Comfly Doubao Seedream4.0",
    "Comfly_Seedream_5": "Comfly Seedream 5.0 / V5 Pro",
    "Comfly_Doubao_Seededit": "Comfly Doubao Seededit3.0",
    "Comfly_Doubao_Seedance2_0": "Comfly Doubao Seedance 2.0",
    "Comfly_Doubao_Seedance2_0_AssetIdBundle": "Comfly Doubao Seedance 2.0 Asset ID Bundle",
    "Comfly_Doubao_Seedance2_0_Asset": "Comfly Doubao Seedance 2.0 Asset Upload",
    "Comfly_MiniMax_video": "Comfly MiniMax Hailuo Video",
    "Comfly_suno_description": "Comfly Suno Description",
    "Comfly_suno_lyrics": "Comfly Suno Lyrics",
    "Comfly_suno_custom": "Comfly Suno Custom",
    "Comfly_suno_upload": "Comfly Suno Upload",
    "Comfly_suno_upload_extend": "Comfly Suno Upload Extend",
    "Comfly_suno_cover": "Comfly Suno Cover",
    "Comfly_vidu_img2video": "Comfly Vidu Image2Video",
    "Comfly_vidu_text2video": "Comfly_vidu_text2video",
    "Comfly_vidu_ref2video": "Comfly_vidu_ref2video",
    "Comfly_vidu_start-end2video": "Comfly_vidu_start-end2video",
}


__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

# BEGIN LOCAL COMFLY SEEDANCE 2.5
from .nodes.nodes_seedance25 import Comfly_Doubao_Seedance2_5
WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS["Comfly_Doubao_Seedance2_5"] = Comfly_Doubao_Seedance2_5
NODE_DISPLAY_NAME_MAPPINGS["Comfly_Doubao_Seedance2_5"] = "Comfly Doubao Seedance 2.5"
# END LOCAL COMFLY SEEDANCE 2.5
from .nodes.nodes_google import Comfly_nano_banana3_edit
from .nodes.nodes_nano_banana_gallery import ComflyLayerGallery
NODE_CLASS_MAPPINGS["ComflyNanoBanana3Edit"] = Comfly_nano_banana3_edit
NODE_DISPLAY_NAME_MAPPINGS["ComflyNanoBanana3Edit"] = "Comfly Nano Banana 3 (Gemini)"
NODE_CLASS_MAPPINGS["ComflyLayerGallery"] = ComflyLayerGallery
NODE_DISPLAY_NAME_MAPPINGS["ComflyLayerGallery"] = "Comfly 图层预览 / 保存"

# Local Seedream 5.5 adapter (separate from the 5.0 and Pro nodes).
from .nodes.nodes_seedream55 import Comfly_Seedream_55
NODE_CLASS_MAPPINGS["Comfly_Seedream_55"] = Comfly_Seedream_55
NODE_DISPLAY_NAME_MAPPINGS["Comfly_Seedream_55"] = "Comfly Seedream 5.5"

from .nodes.nodes_kling4 import Comfly_Kling_Video_4
NODE_CLASS_MAPPINGS["Comfly_Kling_Video_4"] = Comfly_Kling_Video_4
NODE_DISPLAY_NAME_MAPPINGS["Comfly_Kling_Video_4"] = "Comfly 可灵 Kling Video 4.0 / Flash"
