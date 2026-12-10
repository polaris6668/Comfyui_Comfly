import { app } from "../../scripts/app.js";

const GALLERY_NODE = "ComflyLayerGallery";

function imageUrl(image) {
    const query = new URLSearchParams({
        filename: image.filename,
        subfolder: image.subfolder || "",
        type: image.type || "output",
    });
    return `/view?${query.toString()}`;
}

function buildGallery(node) {
    const root = document.createElement("div");
    root.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;padding:6px;max-height:260px;overflow:auto;box-sizing:border-box;background:#171717;border-radius:6px;";

    const empty = document.createElement("div");
    empty.textContent = "运行后显示已保存的图片";
    empty.style.cssText = "color:#aaa;font-size:12px;padding:8px;";
    root.append(empty);

    const widget = node.addDOMWidget("comfly_layer_gallery", "div", root, {
        serialize: false,
        hideOnZoom: false,
    });
    widget.computeSize = () => [node.size?.[0] || 320, 160];
    node.setSize([Math.max(node.size?.[0] || 340, 340), Math.max(node.size?.[1] || 300, 300)]);

    node.comflyGalleryShow = (images) => {
        root.replaceChildren();
        if (!images?.length) {
            empty.textContent = "没有收到图片";
            root.append(empty);
            return;
        }
        for (const image of images) {
            const src = imageUrl(image);
            const tile = document.createElement("button");
            tile.type = "button";
            tile.title = `点击查看大图：${image.filename}`;
            tile.style.cssText = "width:96px;height:96px;padding:0;border:1px solid #555;border-radius:5px;background:#222;cursor:zoom-in;overflow:hidden;";
            const thumb = document.createElement("img");
            thumb.src = src;
            thumb.alt = image.filename;
            thumb.style.cssText = "width:100%;height:100%;object-fit:contain;";
            tile.append(thumb);
            tile.addEventListener("click", () => {
                const overlay = document.createElement("div");
                overlay.style.cssText = "position:fixed;inset:0;z-index:100000;background:rgba(0,0,0,.88);display:flex;align-items:center;justify-content:center;padding:24px;cursor:zoom-out;";
                const full = document.createElement("img");
                full.src = src;
                full.alt = image.filename;
                full.style.cssText = "max-width:95vw;max-height:95vh;object-fit:contain;box-shadow:0 4px 32px #000;cursor:default;";
                overlay.append(full);
                overlay.addEventListener("click", (event) => {
                    if (event.target === overlay) overlay.remove();
                });
                document.addEventListener("keydown", function closeOnEscape(event) {
                    if (event.key === "Escape") {
                        overlay.remove();
                        document.removeEventListener("keydown", closeOnEscape);
                    }
                });
                document.body.append(overlay);
            });
            root.append(tile);
        }
    };
    return widget;
}

app.registerExtension({
    name: "Comfly.NanoBananaLayerGallery",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== GALLERY_NODE) return;
        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function (...args) {
            const result = onNodeCreated?.apply(this, args);
            buildGallery(this);
            return result;
        };
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            const result = onExecuted?.apply(this, arguments);
            const images = output?.images || [];
            this.comflyGalleryShow?.(images);
            return result;
        };
    },
});
