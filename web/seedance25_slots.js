import { app } from "../../scripts/app.js";

// Each media type shows two empty slots; connecting the last one reveals the next,
// up to Seedance 2.5's documented caps (30 images / 10 videos / 10 audios).
const groups = [["ref_image", "IMAGE", 30], ["video", "VIDEO", 10], ["audio", "AUDIO", 10]];

function syncSlots(node) {
    if (!Array.isArray(node.inputs)) return;
    let changed = false;
    for (const [prefix, type, max] of groups) {
        const pattern = new RegExp(`^${prefix}(\\d+)$`);
        let last = 0;
        for (const input of node.inputs) {
            const match = pattern.exec(input.name);
            if (match && input.link != null) last = Math.max(last, Number(match[1]));
        }
        const visible = Math.min(max, Math.max(2, last + 1));
        for (let idx = node.inputs.length - 1; idx >= 0; idx--) {
            const input = node.inputs[idx];
            const match = pattern.exec(input.name);
            // LiteGraph reindexes links to later inputs when removeInput is used.
            if (match && Number(match[1]) > visible && input.link == null) {
                node.removeInput(idx);
                changed = true;
            }
        }
        for (let i = 1; i <= visible; i++) {
            const name = `${prefix}${i}`;
            if (!node.inputs.some(input => input.name === name)) {
                node.addInput(name, type, { shape: 7 });
                changed = true;
            }
        }
    }
    if (changed) {
        node.setSize([node.size[0], node.computeSize()[1]]);
        node.setDirtyCanvas(true, true);
    }
}

const queued = new WeakSet();
function schedule(node) {
    if (queued.has(node)) return;
    queued.add(node);
    // Let configure/connection bookkeeping finish before slot indexes change.
    queueMicrotask(() => {
        queued.delete(node);
        syncSlots(node);
    });
}

app.registerExtension({
    name: "Comfly.Seedance25.ProgressiveSlots",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "Comfly_Doubao_Seedance2_5") return;
        const configure = nodeType.prototype.configure;
        nodeType.prototype.configure = function (info, ...rest) {
            const values = info?.widgets_values;
            if (Array.isArray(values)) {
                const oldMode = values.findIndex((value, i) => i <= 1 &&
                    ["Text", "Frames", "Reference", "Edit", "Extend", "Outpaint"].includes(value) &&
                    Number.isInteger(values[i + 1]) && typeof values[i + 2] === "string");
                if (oldMode >= 0) {
                    const migrated = values.slice();
                    migrated.splice(oldMode, 1);
                    info = { ...info, widgets_values: migrated };
                }
            }
            return configure.call(this, info, ...rest);
        };
        for (const method of ["onNodeCreated", "onConfigure", "onConnectionsChange"]) {
            const previous = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                const result = previous?.apply(this, args);
                schedule(this);
                return result;
            };
        }
    },
});
