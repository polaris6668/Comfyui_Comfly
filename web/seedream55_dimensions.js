import { app } from "../../scripts/app.js";

const dimensions = ["custom_width", "custom_height"];
const presetOptions = ["background", "output_format"];
const layoutGroup = [...dimensions, ...presetOptions];

function arrangeWidgets(node, group) {
    const widgets = node.widgets ?? [];
    const start = widgets.findIndex(widget => widget.name === "aspect_ratio") + 1;
    if (!start) return;
    const ordered = group.map(name => widgets.find(widget => widget.name === name));
    if (ordered.some(widget => !widget)) return;
    if (ordered.every((widget, i) => widgets[start + i] === widget)) return;
    // Reorder in one operation so the frontend can update its widget store.
    const remaining = widgets.filter(widget => !layoutGroup.includes(widget.name));
    remaining.splice(start, 0, ...ordered);
    node.widgets = remaining;
}

function syncVisibility(node, resize = true) {
    const ratio = node.widgets?.find(widget => widget.name === "aspect_ratio");
    if (!ratio) return;
    const hidden = ratio.value !== "custom";
    const fields = node.widgets.filter(widget => dimensions.includes(widget.name));
    if (fields.every(widget => widget.hidden === hidden)) return;
    const oldHeight = node.computeSize()[1];
    for (const widget of fields) widget.hidden = hidden;
    const minHeight = node.computeSize()[1];
    const height = node.size[1] + (resize ? minHeight - oldHeight : 0);
    node.setSize([node.size[0], Math.max(minHeight, height)]);
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "Comfly.Seedream55.CustomDimensions",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "Comfly_Seedream_55") return;
        const proto = nodeType.prototype;

        const created = proto.onNodeCreated;
        proto.onNodeCreated = function (...args) {
            const result = created?.apply(this, args);
            arrangeWidgets(this, layoutGroup);
            syncVisibility(this);
            return result;
        };

        const configure = proto.configure;
        proto.configure = function (...args) {
            // Older workflows store widget values by index, in backend order.
            arrangeWidgets(this, [...presetOptions, ...dimensions]);
            try {
                return configure.apply(this, args);
            } finally {
                arrangeWidgets(this, layoutGroup);
                syncVisibility(this, false);
            }
        };

        const serialize = proto.onSerialize;
        proto.onSerialize = function (data) {
            // Keep writing the same positional order, even without this extension.
            const group = this.widgets?.filter(widget => widget.serialize !== false) ?? [];
            const start = group.findIndex(widget => widget.name === "aspect_ratio") + 1;
            const values = data.widgets_values;
            if (values && start && layoutGroup.every((name, i) => group[start + i]?.name === name)) {
                const [width, height, background, format] = values.slice(start, start + 4);
                values.splice(start, 4, background, format, width, height);
            }
            return serialize?.call(this, data);
        };

        const changed = proto.onWidgetChanged;
        proto.onWidgetChanged = function (name, ...args) {
            const result = changed?.call(this, name, ...args);
            if (name === "aspect_ratio") syncVisibility(this);
            return result;
        };
    },
});
