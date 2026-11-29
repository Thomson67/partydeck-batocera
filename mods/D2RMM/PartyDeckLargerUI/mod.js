const layoutDirectory = "global\\ui\\layouts\\";
const controller = "controller/";
const originalFiles = new Map();

function modPath(relative) {
  return layoutDirectory + relative.replace(/\//g, "\\");
}

function readLayout(relative) {
  const key = relative.toLowerCase().replace(/\\/g, "/");
  if (!originalFiles.has(key)) {
    try {
      originalFiles.set(key, D2RMM.readJson(modPath(key)));
    } catch (error) {
      if (!/Failed to (?:read|find) file|Failed to open file in CASC storage/i.test(String(error))) {
        throw error;
      }
      originalFiles.set(key, null);
    }
  }
  return originalFiles.get(key);
}

function mergeWidget(base, widget) {
  if (!base) return widget;
  const result = { ...base, ...widget, fields: { ...base.fields, ...widget.fields } };
  if (widget.children) {
    const siblings = [...(base.children ?? [])];
    result.children = widget.children.map(child => {
      const index = siblings.findIndex(other => other.name === child.name && other.type === child.type);
      return mergeWidget(index < 0 ? null : siblings.splice(index, 1)[0], child);
    });
  }
  return result;
}

function mergedRoot(relative, visited = []) {
  const file = readLayout(relative);
  const key = relative.toLowerCase().replace(/\\/g, "/");
  if (!file || visited.includes(key)) return null;
  const parent = file.basedOn ? mergedRoot(file.basedOn, [...visited, key]) : null;
  if (file.basedOn && !parent) return null;
  return mergeWidget(parent, file);
}

function resolve(value, profile, visited = []) {
  if (typeof value !== "string" || !value.startsWith("$")) return value;
  const key = value.slice(1);
  if (visited.includes(key)) return undefined;
  return resolve(profile[key], profile, [...visited, key]);
}

function rectObject(value, profile) {
  const source = resolve(value, profile);
  if (!source || typeof source !== "object") return null;
  return Array.isArray(source)
    ? { x: source[0], y: source[1], width: source[2], height: source[3] }
    : source;
}

function scaleRect(value, factor, offset, profile) {
  const rect = rectObject(value, profile);
  if (!rect) return null;
  const x = resolve(rect.x ?? 0, profile);
  const y = resolve(rect.y ?? 0, profile);
  const scale = resolve(rect.scale ?? 1, profile);
  if (![x, y, scale].every(Number.isFinite) || scale <= 0) return null;
  return {
    ...rect,
    x: x * factor,
    y: y * factor + offset,
    scale: scale * factor,
  };
}

function editChildren(node, edit) {
  return (node.children ?? []).map(child => {
    const output = edit(child, node);
    return child.children ? { ...output, children: editChildren(output, edit) } : output;
  });
}

function replaceFields(widget, fields) {
  return { ...widget, fields: { ...widget.fields, ...fields } };
}

function renderLayouts(config, section) {
  const hudScale = Number(config.hudScale ?? 120);
  const panelScale = Number(config.panelScale ?? 105);
  const potionScale = Number(config.potionScale ?? 110);
  const promptScale = Number(config.promptScale ?? 125);
  const hudBottomGap = Number(config.hudBottomGap ?? 10);
  const menuTextFit = config.menuTextFit ?? "adjusted";
  const menuLayout = config.menuLayout ?? "wide";
  if (![100, 110, 120, 130].includes(hudScale)
    || ![100, 105, 108, 110].includes(panelScale)
    || ![100, 105, 110, 115].includes(potionScale)
    || ![100, 115, 125, 135].includes(promptScale)
    || ![0, 6, 10, 14].includes(hudBottomGap)
    || !["original", "adjusted", "compact"].includes(menuTextFit)
    || !["wide", "original"].includes(menuLayout)) {
    throw new Error("PartyDeck Larger UI: unsupported scale.");
  }

  const outputFiles = new Map();
  function stageRect(relative, file, fields, factor, profile, pivotY, shiftY = 0) {
    const anchor = resolve(fields.anchor, profile);
    const anchorY = resolve(anchor?.y ?? 0, profile);
    if (!Number.isFinite(anchorY) || fields.fitToParent || fields.fitToScreen) return false;
    // Controller layouts use a 2160-unit high canvas. Scale about the middle
    // of the menu frame; the HUD instead uses its own bottom anchor.
    const offset = pivotY === undefined ? 0 : (factor - 1) * (anchorY * 2160 - pivotY);
    const rect = scaleRect(fields.rect, factor, offset + shiftY, profile);
    if (!rect) return false;
    outputFiles.set(relative, { ...file, fields: { ...file.fields, rect } });
    return true;
  }

  const controllerHD = controller + "_profilehd.json";
  const controllerLV = controller + "_profilelv.json";
  const allOriginal = hudBottomGap === 0 && menuTextFit === "original" && menuLayout === "original"
    && [hudScale, panelScale, potionScale, promptScale].every(value => value === 100);
  const profiles = allOriginal ? {} : {
    ...readLayout("_profilehd.json"),
    ...readLayout(controllerHD),
    ...readLayout(controllerLV),
  };

  function growBelt(fields) {
    const cell = resolve(fields.cellSize ?? "$ItemCellSize", profiles);
    const pad = resolve(fields.cellPadding, profiles);
    const row = resolve(fields.cellOffsetInRow, profiles) ?? {};
    const item = resolve(fields.itemOffsetInCell, profiles) ?? {};
    const rect = scaleRect(fields.rect, 1, 0, profiles);
    if (!cell || !pad || !rect) return null;
    const cx = resolve(cell.x, profiles);
    const cy = resolve(cell.y, profiles);
    const px = resolve(pad.x, profiles);
    const py = resolve(pad.y, profiles);
    const centerX = resolve(row.x ?? 0, profiles) + resolve(item.x ?? 0, profiles) + cx / 2;
    const centerY = resolve(row.y ?? 0, profiles) + resolve(item.y ?? 0, profiles) + cy / 2;
    if (![cx, cy, px, py, centerX, centerY].every(Number.isFinite) || cx <= 0 || cy <= 0 || px < 0 || py < 0) {
      return null;
    }
    // Scale the drawn potion, while keeping the pitch of the four native
    // belt slots. Limit the extra size to the space in the built-in padding.
    const factor = Math.min(potionScale / 100, (cx + px) / cx, (cy + py) / cy);
    if (factor <= 1) return null;
    return {
      rect: {
        ...rect,
        x: rect.x - (factor - 1) * rect.scale * centerX,
        y: rect.y - (factor - 1) * rect.scale * centerY,
        scale: rect.scale * factor,
      },
      cellPadding: {
        ...pad,
        x: Math.max(0, (cx + px) / factor - cx),
        y: Math.max(0, (cy + py) / factor - cy),
      },
    };
  }

  function editHud(widget) {
    const fields = widget.fields ?? {};
    if (potionScale !== 100 && widget.type === "BeltWidget" && widget.name === "Belt") {
      const belt = growBelt(fields);
      if (belt) return replaceFields(widget, belt);
    }
    if (promptScale !== 100 && (
      widget.type === "SkillButtonPromptWidget" || ["LTButtonPrompt", "RunButtonPrompt"].includes(widget.name)
    )) {
      const rect = scaleRect(fields.rect ?? {}, 1, 0, profiles);
      if (rect) {
        const factor = promptScale / 100;
        // The prompt is at the bottom edge of its slot. Let the extra height
        // grow into the slot instead of past the bottom of the viewport.
        return replaceFields(widget, {
          rect: { ...rect, y: rect.y - 40 * (factor - 1), scale: rect.scale * factor },
        });
      }
    }
    return widget;
  }

  if (section !== "menus" && (hudBottomGap !== 0 || [hudScale, potionScale, promptScale].some(value => value !== 100))) {
    const relatives = [
      controller + "hudpanelhd.json",
      controller + "pc/hudpanelhd.json",
      controller + "pc/handheld/hudpanelhd.json",
    ];
    for (const relative of relatives) {
      const file = readLayout(relative);
      if (!file) continue;
      const root = mergedRoot(relative);
      if (root?.type !== "HUDPanelHD") {
        continue;
      }
      if (hudScale !== 100 || hudBottomGap !== 0) {
        // One screen pixel at 540p corresponds to four layout units.
        stageRect(relative, file, root.fields, hudScale / 100, profiles, undefined, -4 * hudBottomGap);
      }
      if (potionScale !== 100 || promptScale !== 100) {
        outputFiles.set(relative, { ...(outputFiles.get(relative) ?? file), children: editChildren(root, editHud) });
      }
    }
  }

  if (section === "hud") return outputFiles;

  function fitLabelStyle(source, cap, kerning, leading, wrap) {
    const style = resolve(source, profiles);
    if (!style || typeof style !== "object") return null;
    const size = resolve(style.pointSize, profiles);
    const spacing = resolve(style.spacing, profiles) ?? {};
    const oldKerning = resolve(spacing.kerning, profiles);
    const oldLeading = resolve(spacing.leading, profiles);
    return {
      ...style,
      pointSize: Number.isFinite(size) && size > 0 ? Math.min(size, cap) : cap,
      spacing: {
        ...spacing,
        kerning: Number.isFinite(oldKerning) ? Math.min(oldKerning, kerning) : kerning,
        leading: Number.isFinite(oldLeading) ? Math.min(oldLeading, leading) : leading,
      },
      ...(wrap ? { options: { ...resolve(style.options, profiles), lineWrap: true } } : {}),
    };
  }

  function fitFrontEndButtons() {
    // Both the stock front end and D2RLoader use this profile style. Keep
    // their menu layouts in place, including the loader's multiplayer button.
    const key = "StyleFEButtonText";
    const cap = menuTextFit === "compact" ? 22 : 28;
    for (const relative of ["_profilehd.json", "_profilelv.json", controllerHD, controllerLV]) {
      const profile = outputFiles.get(relative) ?? readLayout(relative);
      if (profile?.[key] === undefined) continue;
      // Leave room for PartyDeck's optional text enlargement at launch.
      const style = fitLabelStyle(profile[key], cap, 0.8, 0.9, false);
      if (!style) continue;
      outputFiles.set(relative, {
        ...profile,
        [key]: {
          ...style,
          options: { ...resolve(style.options, profiles), lineWrap: false },
        },
      });
    }
  }

  function menuLabelFields(widget, kind) {
    const fields = widget.fields ?? {};
    const compact = menuTextFit === "compact";
    if (kind === "item-tabs" && widget.type === "TabBarWidget") {
      const textStyle = fitLabelStyle(fields.textStyle, compact ? 24 : 29, 0.86, 0.9, false);
      return textStyle ? { textStyle } : null;
    }

    if (widget.type !== "TextBoxWidget") return null;
    const skill = kind === "skills" && /^TextTab[0-9]+$/i.test(widget.name);
    const stat = kind === "stats" && /^(?:[a-z]+ResistanceTitle|Attack[a-z]+Title)$/i.test(widget.name);
    const party = kind === "party"
      && /^(?:PlayerName|PlayerInfo|PartyInfoText|.+HeadingText)$/i.test(widget.name);
    if (!skill && !stat && !party) return null;

    const cap = compact ? 24 : skill ? 29 : 31;
    const leading = stat ? 0.78 : 0.86;
    const style = fitLabelStyle(fields.style, cap, 0.87, leading, skill || party);
    if (!style) return null;

    const altStyle = fitLabelStyle(fields.altStyle ?? fields.style, cap - 4, 0.8, leading, skill || party);
    return { style, ...(altStyle ? { useAltStyleIfDoesntFit: true, altStyle } : {}) };
  }

  function fitPanelLabels(file, effective, kind) {
    if (!effective.children?.length) return file;
    // The effective child list has the same order as its local definition.
    // When a list is inherited, name/type references keep its original fields.
    const source = file.children ?? effective.children.map(({ type, name }) => ({ type, name }));
    let changed = false;
    const children = source.map((child, index) => {
      const original = effective.children[index];
      const fields = menuLabelFields(original, kind);
      const output = fitPanelLabels(fields ? replaceFields(child, fields) : child, original, kind);
      changed ||= output !== child;
      return output;
    });
    return changed ? { ...file, children } : file;
  }

  const overlay = resolve(profiles.ControllerOverlayRect, profiles);
  const overlayY = resolve(overlay?.y, profiles);
  const overlayHeight = resolve(overlay?.height, profiles);
  const pivotY = Number.isFinite(overlayY) && Number.isFinite(overlayHeight) ? overlayY + overlayHeight / 2 : 980;
  const factor = panelScale / 100;

  if (panelScale !== 100) {
    // Stock artwork uses its own intrinsic width. The original uniform
    // scale moves the whole controller frame as a single unit.
    for (const relative of [controllerHD, controllerLV]) {
      const file = readLayout(relative);
      if (!file) continue;
      const output = { ...file };
      let changed = false;
      for (const key of ["ControllerOverlayRect", "UISwitcherRect"]) {
        if (!Object.prototype.hasOwnProperty.call(file, key)) continue;
        const rect = scaleRect(file[key], factor, (1 - factor) * pivotY, profiles);
        if (!rect) continue;
        output[key] = rect;
        changed = true;
      }
      if (changed) outputFiles.set(relative, output);
    }
  }

  const scalablePanels = new Set([
    "playerinventoryoriginallayouthd.json", "playerinventoryexpansionlayouthd.json",
    "bankoriginallayouthd.json", "bankexpansionlayouthd.json",
    "vendorpanellayouthd.json", "tradelayouthd.json",
    "horadriccubelayouthd.json", "imbueitemspanelhd.json", "hirelinginventorypanelhd.json",
  ]);
  const labelPanels = new Map([
    ["bankoriginallayouthd.json", "item-tabs"], ["bankexpansionlayouthd.json", "item-tabs"],
    ["vendorpanellayouthd.json", "item-tabs"], ["skillstreepanelhd.json", "skills"],
    ["characterstatspanelhd.json", "stats"], ["partypanelhd.json", "party"],
  ]);

  for (const name of new Set([...scalablePanels, ...labelPanels.keys()])) {
    const applyScale = panelScale !== 100 && scalablePanels.has(name);
    const labelKind = menuTextFit !== "original" ? labelPanels.get(name) : undefined;
    if (!applyScale && !labelKind) continue;

    const relative = controller + name;
    const controllerFile = readLayout(relative);
    // Some versions share the trade layout with the keyboard UI.
    const base = !controllerFile && name === "tradelayouthd.json" ? mergedRoot(name) : null;
    if (!controllerFile && !base) continue;
    const root = controllerFile ? mergedRoot(relative) : base;
    if (!root) {
      continue;
    }

    const file = controllerFile ?? { basedOn: name, type: base.type, name: base.name };
    if (applyScale) stageRect(relative, file, root.fields, factor, profiles, pivotY);
    if (!labelKind) continue;

    // Adapt only the type inside the stock bounds. Asset placement and
    // activation rectangles must continue to share the same coordinates.
    const source = outputFiles.get(relative) ?? file;
    const fitted = fitPanelLabels(source, root, labelKind);
    if (fitted !== source) outputFiles.set(relative, fitted);
  }

  function menuBackground(name, rect, opacity = 0.96) {
    return {
      name, type: "RectangleWidget",
      fields: {
        rect,
        color: [0.045, 0.04, 0.035, opacity],
        borderColor: [0.51, 0.43, 0.28, 0.85],
        drawBorder: true,
      },
    };
  }

  function widenSkillsTabs(relative) {
    const file = outputFiles.get(relative) ?? readLayout(relative);
    const root = mergedRoot(relative);
    if (!file?.children || root?.type !== "SkillsTreePanel") return;

    const tabs = root.children.filter(widget => widget.type === "TabWidget" && /^Tab[0-9]+$/.test(widget.name));
    if (tabs.length < 3 || tabs.length > 5) return;
    const pairs = tabs.map(tab => {
      const label = root.children.find(widget => widget.name === "Text" + tab.name);
      const rect = scaleRect(tab.fields?.rect ?? {}, 1, 0, profiles);
      const anchor = resolve(tab.fields?.anchor, profiles);
      return {
        tab, label, rect,
        anchored: Boolean(anchor && (resolve(anchor.x, profiles) || resolve(anchor.y, profiles))),
        activation: rectObject(tab.fields?.activationRect, profiles),
        text: rectObject(label?.fields?.rect, profiles),
      };
    });
    if (pairs.some(({ activation, text, rect, anchored }) => !activation || !text || !rect || anchored
      || ![activation.x, activation.y, activation.width, activation.height, text.x, text.y, text.width, text.height].every(Number.isFinite)
      || activation.width <= 0 || activation.height <= 0 || text.width <= 0 || text.height <= 0)) return;

    pairs.sort((a, b) => a.text.x - b.text.x);
    const first = pairs[0].text;
    const last = pairs[pairs.length - 1].text;
    const originalWidth = last.x + last.width - first.x;
    const frameWidth = resolve(overlay?.width, profiles);
    // Use the wings of the stock frame. Keep a little space for the triggers
    // and keep the strip centered about the original tab labels.
    const width = Math.min(originalWidth + 1000, (Number.isFinite(frameWidth) ? frameWidth : 2880) - 440);
    if (width <= originalWidth) return;
    const left = first.x + (originalWidth - width) / 2;
    const slot = width / pairs.length;
    const size = Math.floor(slot) - 6;
    const patches = new Map();
    const backgrounds = pairs.map(({ tab, text }, index) => menuBackground("PartyDeck" + tab.name, {
      x: Math.round(left + index * slot), y: text.y - 10, width: size, height: text.height + 20,
    }, 1));
    const top = Math.min(...pairs.map(({ text, activation, rect }) => (
      Math.min(text.y - 18, rect.y + rect.scale * (activation.y - 10))
    )));
    const bottom = Math.max(...pairs.map(({ text, activation, rect }) => (
      Math.max(text.y + text.height + 24, rect.y + rect.scale * (activation.y + activation.height + 14))
    )));
    const band = { x: Math.round(left), y: top, width: Math.ceil(width), height: bottom - top };
    for (const [index, { tab, label, activation, text, rect: origin }] of pairs.entries()) {
      const x = Math.round(left + index * slot);
      patches.set(tab.name, widget => {
        const active = replaceFields(widget, {
          activationRect: { ...activation, x: x + activation.x - text.x, width: size },
        });
        const children = widget.children ?? tab.children?.map(({ type, name }) => ({ type, name })) ?? [];
        // Each skill page draws its own art, including a fixed-width selected
        // strip baked into the sprite. Paint over that strip after the art and
        // let the native page visibility select the matching wide background.
        const toTabRect = rect => ({
          x: (rect.x - origin.x) / origin.scale,
          y: (rect.y - origin.y) / origin.scale,
          width: rect.width / origin.scale,
          height: rect.height / origin.scale,
        });
        const mask = menuBackground("PartyDeckSkillStripMask", toTabRect(band), 1);
        return {
          ...active,
          children: [
            ...children,
            replaceFields(mask, { drawBorder: false }),
            ...backgrounds.map((background, tabIndex) => replaceFields(background, {
              rect: toTabRect(background.fields.rect),
              ...(tabIndex === index ? { color: [0.22, 0.225, 0.23, 1] } : {}),
            })),
          ],
        };
      });
      patches.set(label.name, widget => {
        const cap = menuTextFit === "compact" ? 28 : 42;
        const style = fitLabelStyle(label.fields.style, cap, 0.9, 0.82, true);
        const altStyle = fitLabelStyle(label.fields.altStyle ?? label.fields.style, cap - 5, 0.8, 0.82, true);
        return replaceFields(widget, {
          rect: { ...text, x: x + 12, width: size - 24 },
          ...(style && menuTextFit !== "original" ? {
            style, ...(altStyle ? { useAltStyleIfDoesntFit: true, altStyle } : {}),
          } : {}),
        });
      });
    }
    for (const [name, offset] of [["TabLeftIndicator", left - first.x], ["TabRightIndicator", left - first.x + width - originalWidth]]) {
      const indicator = root.children.find(widget => widget.name === name);
      const rect = rectObject(indicator?.fields?.rect, profiles);
      if (Number.isFinite(rect?.x)) patches.set(name, widget => replaceFields(widget, { rect: { ...rect, x: rect.x + offset } }));
    }

    const children = file.children.map(widget => patches.get(widget.name)?.(widget) ?? widget);
    const firstTab = children.findIndex(widget => widget.name === tabs[0].name);
    if (firstTab < 0) return;
    children.splice(firstTab, 0, ...backgrounds);
    outputFiles.set(relative, { ...file, children });
  }

  function widenOptions() {
    const rect = rectObject(profiles.OptionsPanelRect, profiles);
    const col1 = resolve(profiles.OptionsTableColumn1, profiles);
    const col2 = resolve(profiles.OptionsTableColumn2, profiles);
    const x = resolve(rect?.x, profiles);
    const y = resolve(rect?.y, profiles);
    const width = resolve(rect?.width, profiles);
    const height = resolve(rect?.height, profiles);
    const firstWidth = resolve(col1?.width, profiles);
    const secondWidth = resolve(col2?.width, profiles);
    if (![x, y, width, height, firstWidth, secondWidth].every(Number.isFinite)
      || width <= 0 || height <= 0 || firstWidth <= 0 || secondWidth <= 0) return;

    const frameWidth = resolve(overlay?.width, profiles);
    const expanded = Math.min(width + 860, (Number.isFinite(frameWidth) ? frameWidth : 2880) - 260);
    if (expanded <= width) return;
    const newRect = { ...rect, x: x + (width - expanded) / 2, width: expanded };
    // Leave the control column unchanged and give the extra room to labels.
    // A two-line label must fit without drawing over the next scroll row.
    const labelWidth = firstWidth + expanded - width;
    const rowHeight = resolve(profiles.OptionsTableRowHeight, profiles);
    const overrides = {
      OptionsPanelRect: newRect,
      OptionsTableColumn1: { ...col1, width: labelWidth },
      OptionsTableRowHeight: Math.max(142, Number.isFinite(rowHeight) ? rowHeight : 0),
    };

    // GameplayOptionsPanel uses these controller profile keys, including
    // when D2RLoader supplies its own gameplay panel.
    const hd = outputFiles.get(controllerHD) ?? readLayout(controllerHD);
    if (!hd) return;
    outputFiles.set(controllerHD, { ...hd, ...overrides });
    const lv = outputFiles.get(controllerLV) ?? readLayout(controllerLV);
    if (lv) {
      const local = Object.fromEntries(Object.entries(overrides).filter(([key]) => (
        Object.prototype.hasOwnProperty.call(lv, key)
      )));
      if (Object.keys(local).length) outputFiles.set(controllerLV, { ...lv, ...local });
    }

    const name = "settingspanelhd.json";
    const path = controller + name;
    const controllerFile = readLayout(path);
    const root = mergedRoot(controllerFile ? path : name);
    if (root?.name !== "SettingsPanel" || !root.children?.length) return;
    const file = controllerFile ?? { basedOn: name, type: root.type, name: root.name };
    const children = [...(file.children ?? root.children.map(({ type, name }) => ({ type, name })))];
    const settingsTabs = children.findIndex(widget => widget.name === "OptionsTabs");
    // The settings container draws beneath the active options subpanel.
    // Paint the extra area independently of the intrinsic-width stock sprite.
    const background = menuBackground("PartyDeckWideOptionsBackground", {
      x: newRect.x - 24, y: y - 8, width: expanded + 48, height: height + 8,
    });
    children.splice(settingsTabs < 0 ? children.length : settingsTabs, 0, replaceFields(
      background, { anchor: { x: 0.5, y: 0 } },
    ));
    outputFiles.set(path, { ...file, children });
  }

  if (menuLayout === "wide") {
    for (const prefix of [controller, controller + "pc/", controller + "pc/handheld/"]) {
      widenSkillsTabs(prefix + "skillstreepanelhd.json");
    }
    widenOptions();
  }

  if (menuTextFit !== "original") fitFrontEndButtons();

  return outputFiles;
}

// Bake the same transformations used by the D2RMM UI for PartyDeck.
// Deduplicate complete files across combinations to reuse inherited
// layouts and avoid executing JavaScript on Batocera.
const sectionChoices = {
  hud: { hudScale: [100, 110, 120, 130], potionScale: [100, 105, 110, 115],
         promptScale: [100, 115, 125, 135], hudBottomGap: [0, 6, 10, 14] },
  menus: { panelScale: [100, 105, 108, 110], menuTextFit: ["original", "adjusted", "compact"],
           menuLayout: ["original", "wide"] },
};
const neutral = Object.fromEntries(Object.values(sectionChoices).flatMap(section => (
  Object.entries(section).map(([key, values]) => [key, values[0]])
)));

function choices(entries, values = {}) {
  if (!entries.length) return [values];
  const [[key, options], ...rest] = entries;
  return options.flatMap(value => choices(rest, { ...values, [key]: value }));
}

function exportPartyDeckLayouts(compiled) {
  const payloads = [];
  const contentIds = new Map();
  const intern = data => {
    const encoded = JSON.stringify(data);
    if (!contentIds.has(encoded)) {
      contentIds.set(encoded, payloads.length);
      payloads.push(data);
    }
    return contentIds.get(encoded);
  };
  const sections = {};
  for (const [section, settings] of Object.entries(sectionChoices)) {
    const variants = {};
    for (const selection of choices(Object.entries(settings))) {
      const files = renderLayouts({ ...neutral, ...selection }, section);
      variants[Object.values(selection).join(",")] = Object.fromEntries(
        [...files].map(([path, data]) => [path, intern(data)]),
      );
    }
    sections[section] = variants;
  }
  const original = Object.fromEntries([...compiled.keys()].map(path => [
    path, readLayout(path) === null ? null : intern(readLayout(path)),
  ]));
  D2RMM.writeJson("global\\ui\\partydeck-hud-options.json", { version: 1, sections, payloads, original });
}

// Load source layouts before writing any changes into the D2RMM stack.
const compiled = renderLayouts(config);
exportPartyDeckLayouts(compiled);
for (const [relative, file] of compiled) D2RMM.writeJson(modPath(relative), file);
