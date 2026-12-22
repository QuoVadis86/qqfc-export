"use strict";
const pictureIndex = new Map();
for (const i of db.icons || []) {
  if (i.id == null) continue;
  const key = i.category + ":" + i.id;
  if (!pictureIndex.has(key)) pictureIndex.set(key, []);
  pictureIndex.get(key).push(i);
}
const pictures = (category, row) =>
  pictureIndex.get(category + ":" + row.id) || [];
const assetBytes = (row) =>
  document.getElementById("art-" + db.art[row.file]).textContent;
const pictureURL = (i) => "data:image/webp;base64," + assetBytes(i);
function unlinked(category) {
  const photos = (db.icons || []).filter(
    (i) => i.category === category && i.id == null,
  );
  return photos.length ? [{ name: "未关联图标", photos, models: [] }] : [];
}
function showUnlinked(row) {
  $("panel").innerHTML =
    heading(row.name, "", ["缺少物品编号", "按资源名展示"]) +
    '<section class="gallery unlinked">' +
    row.photos
      .map((pic) =>
        assetLink(
          pic,
          '<img alt="" src="' +
            pictureURL(pic) +
            '"><span>' +
            esc(pic.file.split("/").pop().split(".")[0]) +
            " ↓</span>",
        ),
      )
      .join("") +
    "</section>";
}
function vehicleList() {
  const rows = (db.vehicles || []).map((r) => ({ ...r, models: [] }));
  for (const m of db.models || []) {
    const matches = rows.filter((r) => r.model === m.model);
    if (!matches.length)
      rows.push({ name: m.model, model: m.model, models: [m] });
    for (const r of matches) r.models.push(m);
  }
  const rank = (r) =>
    (r.models.length ? 16 : 0) +
    (r.id === 54653 ? 8 : 0) +
    (pictures("car", r).length ? 4 : 0) +
    (r.named ? 2 : 0);
  return rows.sort((a, b) => rank(b) - rank(a));
}
function thumbnail(category, r) {
  if (r.photos) return '<span class="icon">' + r.photos.length + "</span>";
  const pics = pictures(category, r);
  const pic = pics.find((x) => x.stage === 3) || pics[0];
  if (!pic)
    return (
      '<span class="icon">' +
      (category === "pet"
        ? "Lv." + r.max_level
        : r.models.length
          ? "3D"
          : "—") +
      "</span>"
    );
  return (
    '<img class="thumb" loading="lazy" src="' + pictureURL(pic) + '" alt="">'
  );
}
function assetLink(pic, inner) {
  return (
    '<a href="' +
    pictureURL(pic) +
    '" download="' +
    esc(pic.file.split("/").pop()) +
    '" title="下载 WebP 图标">' +
    inner +
    "</a>"
  );
}
function petGallery(p) {
  const pics = pictures("pet", p);
  if (!pics.length) return "";
  return (
    '<section class="gallery">' +
    pics
      .map((pic) =>
        assetLink(
          pic,
          '<img alt="" src="' +
            pictureURL(pic) +
            '"><span>' +
            esc(pic.shape || "形态 " + pic.stage) +
            " ↓</span>",
        ),
      )
      .join("") +
    "</section>"
  );
}
// Read the packed, single-mesh glTF layout written by qqfc.catalog.models.
function unpackVehicle(m) {
  const raw = atob(assetBytes(m)),
    bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  const header = new DataView(bytes.buffer);
  if (
    header.getUint32(0, true) !== 0x46546c67 ||
    header.getUint32(4, true) !== 2 ||
    header.getUint32(8, true) !== bytes.length
  )
    throw Error("GLB 文件头错误");
  const length = header.getUint32(12, true);
  const doc = JSON.parse(
    new TextDecoder().decode(bytes.subarray(20, 20 + length)),
  );
  const base = 28 + length;
  function values(id) {
    if (id == null) return null;
    const a = doc.accessors[id],
      view = doc.bufferViews[a.bufferView];
    const ArrayType = a.componentType === 5126 ? Float32Array : Uint32Array;
    return new ArrayType(
      bytes.buffer,
      base + view.byteOffset,
      view.byteLength / 4,
    );
  }
  let paint = null;
  if (doc.images) {
    const v = doc.bufferViews[doc.images[0].bufferView],
      start = base + v.byteOffset;
    paint =
      "data:image/png;base64," + btoa(raw.slice(start, start + v.byteLength));
  }
  const parts = doc.meshes[0].primitives.map((p) => {
    const a = p.attributes,
      material = doc.materials[p.material].pbrMetallicRoughness;
    return {
      positions: values(a.POSITION),
      normals: values(a.NORMAL),
      uv: values(a.TEXCOORD_0),
      flipY: false,
      indices: values(p.indices),
      texture: material.baseColorTexture ? paint : null,
      color: material.baseColorFactor[0] < 0.1 ? "#263440" : "#a6bfd2",
    };
  });
  return { bytes, parts };
}
function showVehicle(r, index = 0) {
  const pic = pictures("car", r)[0],
    m = r.models[index];
  const labels = [
    ["", "赛车", "滑板", "摩托", "机甲"][r.group],
    r.factory,
    r.model,
  ].filter(Boolean);
  const download = pic
    ? assetLink(pic, '<span class="action">图标 ↓</span>')
    : "";
  const header = heading(
    r.name,
    r.named ? "#" + r.id : "",
    labels,
    '<div class="controls">' +
      download +
      (m ? btn("导出 GLB ↓", "glb", true) : "") +
      "</div>",
  );
  if (!m) {
    $("panel").innerHTML =
      header +
      '<div class="chart still">' +
      (pic
        ? '<img src="' +
          pictureURL(pic) +
          '" alt="赛车图标"><b>图标 · ' +
          pic.width +
          " × " +
          pic.height +
          "</b>"
        : "") +
      "<small>本地暂无已确认的车身模型</small></div>";
    return;
  }
  const variants =
    r.models.length > 1
      ? '<select id="variant" aria-label="模型版本">' +
        r.models
          .map(
            (v, i) =>
              '<option value="' +
              i +
              '" ' +
              (i === index ? "selected" : "") +
              ">" +
              esc(v.code) +
              "</option>",
          )
          .join("") +
        "</select>"
      : "";
  $("panel").innerHTML =
    header +
    stats([
      ["顶点", fmt(m.vertices)],
      ["三角面", fmt(m.triangles)],
      ["子网格", m.parts],
    ]) +
    '<div class="chart showroom"><canvas id="bodyMesh" aria-label="赛车静态模型"></canvas><div class="split"><b>车身预览</b><div class="controls">' +
    variants +
    btn("−", "minus") +
    btn("＋", "plus") +
    btn("复位", "fit") +
    '</div></div><div class="legend"><small>拖动旋转 · 滚轮缩放 · 双击复位</small></div></div>' +
    '<div class="foot"><div><strong id="material"></strong><p class="sub">独立配件可能缺失，灯光与材质为近似效果。</p></div><small>' +
    esc(m.code) +
    ".glb</small></div>";
  const model = unpackVehicle(m),
    canvas = $("bodyMesh"),
    widget = setupMesh(canvas, model);
  $("material").textContent = canvas.getContext("webgl")
    ? m.textured
      ? "基础车漆 · 其余部件使用中性材质"
      : "中性材质"
    : "简化预览 · 当前浏览器未启用 WebGL";
  stop = () => widget.dispose();
  $("plus").onclick = () => widget.zoom(1.15);
  $("minus").onclick = () => widget.zoom(1 / 1.15);
  $("fit").onclick = widget.reset;
  if ($("variant"))
    $("variant").onchange = (e) => {
      stop();
      showVehicle(r, +e.target.value);
    };
  $("glb").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([model.bytes], { type: "model/gltf-binary" }),
    );
    a.download = m.code + ".glb";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
}
