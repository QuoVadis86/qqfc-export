"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (n) =>
  Number(n).toLocaleString("zh-CN", { maximumFractionDigits: 1 });
const time = (t) =>
  String(Math.floor(t / 60000)).padStart(2, "0") +
  ":" +
  ((t % 60000) / 1000).toFixed(3).padStart(6, "0");
const courses = new Map(db.courses.map((c) => [c.id, c]));
const names = new Map(db.names.map((c) => [c.id, c]));
const mapName = (id) => names.get(id)?.name || "地图 #" + id;
const petName = (id) => db.pets.find((p) => p.id === id)?.name || "宠物 #" + id;
const maps = Array.from(
  new Set([...names.keys(), ...courses.keys()]),
  (id) => ({ id, name: mapName(id), ...names.get(id), geo: courses.get(id) }),
);
const pin = (id, focus) => (id === focus ? -2 : id === 1 ? -1 : 0);
maps.sort(
  (a, b) =>
    pin(a.id, 206) - pin(b.id, 206) ||
    Number(!!b.geo) - Number(!!a.geo) ||
    a.id - b.id,
);
db.pets.sort(
  (a, b) =>
    pin(a.id, 27484) - pin(b.id, 27484) || +b.named - +a.named || a.id - b.id,
);
const cars = vehicleList();
const tabs = {
  map: {
    name: "赛道与场景",
    list: maps,
    filters: ["全部", "有路线", "有影子"],
  },
  pet: {
    name: "宠物配置",
    list: [...db.pets, ...unlinked("pet")],
    filters: ["全部", "有名称", "仅编号", "有图标"],
  },
  car: {
    name: "赛车与载具",
    list: [...cars, ...unlinked("car")],
    filters: ["全部", "有模型", "有图标"],
  },
  replay: { name: "影子文件", list: db.ghosts, filters: [] },
};
let tab = "map",
  filter = 0,
  items = [],
  selected = {
    map: maps[0],
    pet: db.pets[0],
    car: cars[0],
    replay: db.ghosts[0],
  };
let stop = () => {};
const replayFor = (id) => db.ghosts.filter((g) => g.map_id === id);
const btn = (label, id, primary = false) =>
  '<button class="action ' +
  (primary ? "primary" : "") +
  '" id="' +
  id +
  '">' +
  label +
  "</button>";
const tags = (arr) =>
  arr.map((t) => '<span class="tag">' + esc(t) + "</span>").join("");
const stats = (arr) =>
  '<div class="stats">' +
  arr
    .map(
      ([k, v]) =>
        "<div><small>" + esc(k) + "</small><b>" + esc(v) + "</b></div>",
    )
    .join("") +
  "</div>";
const heading = (name, id, labels, action = "") =>
  '<div class="row"><div><h1>' +
  esc(name) +
  " <small>" +
  esc(id) +
  '</small></h1><div class="tags">' +
  tags(labels) +
  "</div></div>" +
  action +
  "</div>";
function save(obj, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
  );
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function bounds(lines) {
  let x0 = Infinity,
    z0 = Infinity,
    x1 = -Infinity,
    z1 = -Infinity;
  for (const line of lines)
    for (const [x, z] of line) {
      x0 = Math.min(x0, x);
      x1 = Math.max(x1, x);
      z0 = Math.min(z0, z);
      z1 = Math.max(z1, z);
    }
  return {
    x: (x0 + x1) / 2,
    z: (z0 + z1) / 2,
    w: Math.max(1, z1 - z0),
    h: Math.max(1, x1 - x0),
  };
}
// X points up. A positive yaw turns from +Z (left) towards +X (up).
function projectXZ([x, z], cx, cz, scale, ox, oy) {
  return [ox - (z - cz) * scale, oy - (x - cx) * scale];
}
function headingRadians(yaw) {
  return ((yaw - 90) * Math.PI) / 180;
}
function icon(m) {
  if (!m.geo?.lines?.length) return '<span class="icon">—</span>';
  const lines = m.geo.lines,
    b = bounds(lines),
    s = Math.min(49 / b.w, 33 / b.h);
  const d = lines
    .map(
      (l) =>
        "M" +
        l
          .filter((_, i) => i % 3 === 0)
          .map((point) =>
            projectXZ(point, b.x, b.z, s, 27, 19)
              .map((n) => n.toFixed(1))
              .join(","),
          )
          .join("L"),
    )
    .join("");
  return (
    '<svg viewBox="0 0 55 39" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" d="' +
    d +
    '"/></svg>'
  );
}
function replayFolders(cards, query) {
  const folders = new Map();
  items.forEach((r, i) => {
    if (!folders.has(r.map_id)) folders.set(r.map_id, []);
    folders.get(r.map_id).push(i);
  });
  $("count").textContent = folders.size + " 张图 · " + items.length + " 场";
  return [...folders]
    .sort(([a], [b]) => mapName(a).localeCompare(mapName(b), "zh-CN") || a - b)
    .map(([id, indices]) => {
      const open = query || id === selected.replay?.map_id;
      const content = indices
        .sort((a, b) => items[a].score_ms - items[b].score_ms)
        .map((i) => cards[i])
        .join("");
      return (
        '<details class="replayFolder"' +
        (open ? " open" : "") +
        ">" +
        '<summary><svg width="18" height="16" viewBox="0 0 18 16" aria-hidden="true">' +
        '<path d="M1 3q0-1 1-1h5l2 2h7q1 0 1 1v8q0 1-1 1H2q-1 0-1-1Z" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>' +
        "<strong>" +
        esc(mapName(id)) +
        "</strong><small>#" +
        id +
        " · " +
        indices.length +
        " 场</small></summary>" +
        content +
        "</details>"
      );
    })
    .join("");
}
function showList() {
  const query = $("search").value.trim().toLowerCase();
  items = tabs[tab].list.filter((r) => {
    if (r.photos)
      return (
        (filter === 0 || tabs[tab].filters[filter] === "有图标") &&
        [r.name, ...r.photos.map((i) => i.file)]
          .join(" ")
          .toLowerCase()
          .includes(query)
      );
    if (
      tab === "map" &&
      ((filter === 1 && !r.geo) || (filter === 2 && !replayFor(r.id).length))
    )
      return false;
    if (
      tab === "pet" &&
      ((filter === 1 && !r.named) ||
        (filter === 2 && r.named) ||
        (filter === 3 && !pictures(tab, r).length))
    )
      return false;
    if (
      tab === "car" &&
      ((filter === 1 && !r.models.length) ||
        (filter === 2 && !pictures(tab, r).length))
    )
      return false;
    const tokens = [
      r.id,
      r.name,
      r.map_id,
      r.title,
      r.model,
      r.factory,
      ...(r.models || []).map((m) => m.code),
      ...(r.tags || []),
      ...Object.values(r.name_sources || {}),
      ...(r.shapes || []).map((x) => x.name),
    ];
    if (tab === "replay")
      tokens.push(mapName(r.map_id), r.driver, time(r.score_ms));
    return tokens.join(" ").toLowerCase().includes(query);
  });
  $("count").textContent = items.length + " 条";
  const cards = items.map((r, i) => {
    const symbol =
      tab === "map"
        ? icon(r)
        : tab === "replay"
          ? '<span class="icon">▷</span>'
          : thumbnail(tab, r);
    const replay = tab === "replay";
    const driver = r.driver || (r.run || r.sourceId ? "未署名车手" : r.title);
    const sub = r.photos
      ? r.photos.length + " 张 · 仅资源名"
      : tab === "map"
        ? "#" + r.id + " · " + (r.geo ? fmt(r.geo.points) + " 个点" : "仅配置")
        : tab === "pet"
          ? "#" + r.id + " · " + r.skills.length + " 级配置"
          : tab === "car"
            ? (r.model || "物品 #" + r.id) + (r.models.length ? " · 3D" : "")
            : (r.frame_count ?? r.frames.length) + " 帧";
    return (
      '<button class="item ' +
      (selected[tab] === r ? "chosen" : "") +
      '" data-i="' +
      i +
      '">' +
      symbol +
      "<div><strong>" +
      esc(replay ? time(r.score_ms) : (r.name ?? r.title)) +
      "</strong><small>" +
      (replay ? '<bdi class="driver">' + esc(driver) + "</bdi> · " : "") +
      esc(sub) +
      "</small></div></button>"
    );
  });
  $("items").innerHTML =
    (tab === "replay" ? replayFolders(cards, query) : cards.join("")) ||
    '<div class="empty">没有匹配的记录</div>';
}
function showFilters() {
  $("filters").innerHTML =
    tab === "replay"
      ? btn("训练样本", "showDataset") + btn("导入轨迹 JSON", "upload")
      : tabs[tab].filters
          .map(
            (s, i) =>
              '<button class="' +
              (filter === i ? "chosen" : "") +
              '" data-filter="' +
              i +
              '">' +
              s +
              "</button>",
          )
          .join("");
}
function switchTab(name, item) {
  tab = name;
  filter = 0;
  if (item) selected[tab] = item;
  for (const b of document.querySelectorAll("nav button"))
    b.classList.toggle("chosen", b.dataset.tab === tab);
  $("search").value = "";
  $("search").placeholder =
    tab === "replay" ? "搜索车手、赛道或编号" : "搜索名称或编号";
  $("search").setAttribute("aria-label", $("search").placeholder);
  $("kind").textContent = tabs[tab].name;
  $("asideTip").textContent =
    tab === "map"
      ? db.names.length + " 条名称配置 · " + courses.size + " 份路线数据"
      : tab === "car"
        ? (db.models || []).length +
          " 份车身模型 · " +
          new Set(
            (db.icons || [])
              .filter((i) => i.category === "car")
              .map((i) => i.file),
          ).size +
          " 张图标"
        : tab === "pet"
          ? db.pets.filter((p) => p.named).length +
            " 个有名称 · " +
            db.pets.filter((p) => !p.named).length +
            " 个仅编号"
          : "影子保存在本机 · JSON 仅本次预览";
  showFilters();
  showList();
  $("items").scrollTop = 0;
  return display();
}
document.querySelector("nav").onclick = (e) => {
  if (e.target.dataset.tab) switchTab(e.target.dataset.tab);
};
$("filters").onclick = (e) => {
  if (e.target.id === "upload") $("file").click();
  if (e.target.id === "showDataset") openDataset();
  if (e.target.dataset.filter !== undefined) {
    filter = Number(e.target.dataset.filter);
    showFilters();
    showList();
    $("items").scrollTop = 0;
  }
};
$("items").onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  selected[tab] = items[+b.dataset.i];
  $("items").querySelector(".chosen")?.classList.remove("chosen");
  b.classList.add("chosen");
  display();
};
$("search").oninput = () => {
  showList();
  $("items").scrollTop = 0;
};
let renderIndex = 0;
async function display() {
  const requestId = ++renderIndex;
  stop();
  stop = () => {};
  $("panel").scrollTop = 0;
  const r = selected[tab];
  if (!r) {
    $("panel").innerHTML =
      tab === "replay"
        ? '<p class="empty">点击「上传影子」选择 REP 或分享图，也可以导入轨迹 JSON。</p>'
        : '<p class="empty">尚未构建这个资源库。可直接上传单人影子查看轨迹。</p>';
    return;
  }
  if (r.photos) showUnlinked(r);
  else if (tab === "map") showMap(r);
  else if (tab === "pet") showPet(r);
  else if (tab === "car") showVehicle(r);
  else {
    if (r.run && !r.frames) {
      $("panel").innerHTML = '<p class="empty">正在加载比赛轨迹…</p>';
      try {
        const data = await readAPI("/api/runs/" + r.run + "/trajectory.json");
        if (requestId !== renderIndex) return;
        Object.assign(r, data);
      } catch (error) {
        if (requestId === renderIndex) $("panel").textContent = error.message;
        return;
      }
    }
    showReplay(r);
  }
}
function chart(isReplay) {
  return (
    '<div class="chart"><canvas id="canvas" aria-label="赛道俯视图"></canvas><div class="split"><b>' +
    (isReplay ? "行驶轨迹" : "赛道俯视图") +
    '</b><div class="controls">' +
    (isReplay ? btn("跟随车辆", "follow") : "") +
    btn("−", "minus") +
    btn("＋", "plus") +
    btn("全图", "fit") +
    '</div></div><div class="legend"><span style="--color:#54eac2">' +
    (isReplay ? "已行驶" : "主线") +
    '</span><span style="--color:#ffb477">' +
    (isReplay ? "车辆" : "分支") +
    "</span><small>拖动平移 · 滚轮缩放</small></div></div>"
  );
}
function showMap(m) {
  const c = m.geo,
    gs = replayFor(m.id);
  const labels = [
    m.stars ? m.stars + " 星" : "",
    m.laps > 0 && m.laps < 99 ? m.laps + " 圈" : "",
    ...(m.tags || []),
  ].filter(Boolean);
  $("panel").innerHTML =
    heading(m.name, "#" + m.id, labels, btn("导出配置 ↓", "save")) +
    (c
      ? stats([
          ["主线长度 · 游戏单位", fmt(c.length)],
          ["赛道点", fmt(c.points)],
          ["检查点", c.checkpoints],
          ["复位点", c.resets],
          ["分岔口", c.forks],
        ]) + chart(false)
      : '<div class="card empty">本地仅有名称配置，尚未提取该场景的路线。</div>') +
    '<div class="foot"><div><strong>' +
    (gs.length ? "关联影子 · " + esc(gs[0].title) : "场景配置") +
    '</strong><p class="sub">' +
    (gs.length
      ? time(gs[0].score_ms) +
        "　/　" +
        (gs[0].frame_count ?? gs[0].frames.length) +
        " 个采样点"
      : esc(m.level || "仅有路线编号")) +
    "</p></div>" +
    (gs.length ? btn("▶　查看回放", "open", true) : "") +
    "</div>";
  $("save").onclick = () => save(m, "map-" + m.id);
  if (gs.length) $("open").onclick = () => switchTab("replay", gs[0]);
  if (c) setupPlot(c.lines);
}
function showPet(p) {
  const slots = [...new Set(p.skills.map((s) => s.slot))];
  const aliases = [...new Set(Object.values(p.name_sources || {}))].filter(
    (x) => x !== p.name,
  );
  const label = [
    "等级上限 " + p.max_level,
    ...(p.shapes || []).map((s) => s.name),
  ];
  const gs = db.ghosts.filter((g) => g.effects.some((e) => e.pet === p.id));
  $("panel").innerHTML =
    heading(p.name, "#" + p.id, label, btn("导出配置 ↓", "save")) +
    petGallery(p) +
    (aliases.length
      ? '<div class="sub">其他配置表名称　' +
        esc(aliases.join(" · ")) +
        "</div>"
      : "") +
    slots
      .map((slot, i) => {
        const levels = p.skills.filter((s) => s.slot === slot);
        return (
          '<section class="feature"><div class="icon">' +
          String(i + 1).padStart(2, "0") +
          '</div><div><div class="row"><h3>技能 ' +
          slot +
          '</h3><select aria-label="技能 ' +
          slot +
          ' 等级" id="lev' +
          i +
          '">' +
          levels
            .map(
              (s, j) =>
                '<option value="' +
                j +
                '" ' +
                (j === levels.length - 1 ? "selected" : "") +
                ">Lv. " +
                s.level +
                "</option>",
            )
            .join("") +
          '</select></div><p id="txt' +
          i +
          '"></p><small id="params' +
          i +
          '"></small></div></section>'
        );
      })
      .join("") +
    (gs.length
      ? '<div class="foot"><div><strong>实战记录 · ' +
        esc(gs[0].title) +
        '</strong><p class="sub">静态等级参数和实战增益可能不同</p></div>' +
        btn("查看触发时段", "open", true) +
        "</div>"
      : "");
  slots.forEach((slot, i) => {
    const select = $("lev" + i),
      levels = p.skills.filter((s) => s.slot === slot);
    select.onchange = () => {
      const s = levels[+select.value];
      $("txt" + i).textContent = s.description || "无描述";
      $("params" + i).textContent =
        "特性 ID　" +
        s.feature_id +
        "　　" +
        (s.params || [])
          .map((v) => "参数 " + v.id + " = " + v.value)
          .join("　");
    };
    select.onchange();
  });
  $("save").onclick = () => save(p, "pet-" + p.id);
  if (gs.length)
    $("open").onclick = async () => {
      await switchTab("replay", gs[0]);
      if (selected.replay !== gs[0] || !$("seek")) return;
      $("seek").value = gs[0].effects.find((e) => e.pet === p.id).start;
      $("seek").dispatchEvent(new Event("input"));
    };
}

function setupPlot(lines, ghost) {
  const canvas = $("canvas"),
    ctx = canvas.getContext("2d"),
    race = ghost?.frames.map((f) => [f.x, f.z]) || [];
  const b = bounds(race.length ? [...lines, race] : lines);
  let cx = b.x,
    cz = b.z,
    scale = 1,
    zoom = 1,
    follow = false,
    cursor = null,
    drag = null;
  function draw(at) {
    if (at) cursor = at;
    const w = canvas.clientWidth,
      h = canvas.clientHeight,
      d = Math.min(2, window.devicePixelRatio || 1);
    if (!w || !h) return;
    if (
      canvas.width !== Math.round(w * d) ||
      canvas.height !== Math.round(h * d)
    ) {
      canvas.width = Math.round(w * d);
      canvas.height = Math.round(h * d);
    }
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.clearRect(0, 0, w, h);
    scale = Math.min((w - 85) / b.w, (h - 166) / b.h) * zoom;
    if (follow && cursor) {
      cx = cursor.x;
      cz = cursor.z;
    }
    const xy = (point) => projectXZ(point, cx, cz, scale, w / 2, h / 2 + 7);
    const [ox, oy] = xy([0, 0]);
    ctx.strokeStyle = "#ffffff0a";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = ox % 32; i < w; i += 32) {
      ctx.moveTo(i, 0);
      ctx.lineTo(i, h);
    }
    for (let i = oy % 32; i < h; i += 32) {
      ctx.moveTo(0, i);
      ctx.lineTo(w, i);
    }
    ctx.stroke();
    ctx.lineJoin = ctx.lineCap = "round";
    function path(points, color, size, end = points.length, tail = null) {
      ctx.beginPath();
      for (let i = 0; i < end; i++) ctx.lineTo(...xy(points[i]));
      if (tail) ctx.lineTo(...xy(tail));
      ctx.strokeStyle = color;
      ctx.lineWidth = size;
      ctx.stroke();
    }
    lines.forEach((l, i) => {
      path(l, "#31404f", ghost ? 7 : 10);
      path(l, ghost ? "#7d93a8" : i ? "#ffb477" : "#54eac2", ghost ? 1.6 : 3.5);
    });
    if (race.length) path(race, "#4fc6bb65", 2);
    if (!ghost && lines[0]?.length) {
      const pts = lines[0],
        start = pts[0],
        end = pts[pts.length - 1];
      const close =
        Math.hypot(start[0] - end[0], start[1] - end[1]) * scale < 56;
      for (const [p, label, color] of close
        ? [[start, "起终点", "#54eac2"]]
        : [
            [start, "起点", "#54eac2"],
            [end, "终点", "#ffb477"],
          ]) {
        const [x, y] = xy(p);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x, y, 6, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "#10202b";
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.font = "bold 13px sans-serif";
        ctx.textAlign = "center";
        const ty = y > h / 2 ? y + 24 : y - 15;
        ctx.lineWidth = 4;
        ctx.strokeText(label, x, ty);
        ctx.fillText(label, x, ty);
      }
    }
    if (cursor) {
      path(race, "#54eac2", 3, cursor.i + 1, [cursor.x, cursor.z]);
      const [x, y] = xy([cursor.x, cursor.z]);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(headingRadians(cursor.yaw));
      ctx.beginPath();
      ctx.moveTo(0, -13);
      ctx.lineTo(8, 9);
      ctx.lineTo(0, 5);
      ctx.lineTo(-8, 9);
      ctx.closePath();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#161c25";
      ctx.stroke();
      ctx.fillStyle = "#ffb477";
      ctx.fill();
      ctx.restore();
    }
  }
  function tracking(on) {
    follow = on;
    if ($("follow")) $("follow").classList.toggle("primary", on);
  }
  function setZoom(n) {
    zoom = Math.max(0.6, Math.min(n, 45));
    draw();
  }
  $("plus").onclick = () => setZoom(zoom * 1.45);
  $("minus").onclick = () => setZoom(zoom / 1.45);
  $("fit").onclick = () => {
    tracking(false);
    cx = b.x;
    cz = b.z;
    setZoom(1);
  };
  if (ghost)
    $("follow").onclick = () => {
      if (follow) $("fit").click();
      else {
        tracking(true);
        setZoom(6);
      }
    };
  canvas.style.touchAction = "none";
  canvas.style.cursor = "grab";
  canvas.onwheel = (e) => {
    e.preventDefault();
    setZoom(zoom * (e.deltaY > 0 ? 0.83 : 1.2));
  };
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    tracking(false);
    drag = [e.clientX, e.clientY, cx, cz];
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    cz = drag[3] + (e.clientX - drag[0]) / scale;
    cx = drag[2] + (e.clientY - drag[1]) / scale;
    draw();
  };
  canvas.onpointerup = canvas.onpointercancel = () => (drag = null);
  const observer = new ResizeObserver(() => draw());
  observer.observe(canvas);
  stop = () => observer.disconnect();
  draw();
  return draw;
}
function sample(frames, t) {
  let i = 0,
    hi = frames.length;
  while (hi - i > 1) {
    const k = (i + hi) >> 1;
    if (frames[k].t <= t) i = k;
    else hi = k;
  }
  const a = frames[i],
    b = frames[i + 1] || a,
    dt = b.t - a.t,
    q = dt ? Math.max(0, Math.min(1, (t - a.t) / dt)) : 0;
  const f = { ...a, i };
  for (const k of ["x", "y", "z", "speed"])
    if (Number.isFinite(a[k]) && Number.isFinite(b[k]))
      f[k] = a[k] + (b[k] - a[k]) * q;
  const prev = frames[Math.max(0, i - 1)],
    base = dt ? a : prev;
  f.yaw =
    Number.isFinite(a.yaw) && Number.isFinite(b.yaw)
      ? a.yaw + (((((b.yaw - a.yaw) % 360) + 540) % 360) - 180) * q
      : (Math.atan2(b.x - base.x, b.z - base.z) * 180) / Math.PI;
  if (!Number.isFinite(f.speed))
    f.speed =
      (Math.hypot(b.x - base.x, b.y - base.y, b.z - base.z) * 3600) /
      (b.t - base.t);
  return f;
}
function setupSkills(frames, jump) {
  const marks = frames.filter(
    (f) => Number.isInteger(f.dazzle_skill) && f.dazzle_skill > 0 && f.dazzle_skill < 256,
  );
  const groups = new Map();
  for (const f of marks) {
    if (!groups.has(f.dazzle_skill)) groups.set(f.dazzle_skill, []);
    groups.get(f.dazzle_skill).push(f);
  }
  const label = (id) => db.skills[id]?.[0] ?? "未映射 #" + id;
  const catalog = $("skillCatalog");
  function filterCatalog() {
    const query = $("skillSearch").value.toLowerCase().trim();
    const results = document.createDocumentFragment();
    for (const [id, [name, symbol]] of Object.entries(db.skills)) {
      if (!(id + " " + name + " " + symbol).toLowerCase().includes(query)) continue;
      const hits = groups.get(Number(id)) || [];
      const button = document.createElement("button");
      button.disabled = !hits.length;
      button.textContent = "#" + id + "　" + name + " · " + hits.length;
      const small = document.createElement("small");
      small.textContent = symbol;
      button.append(small);
      button.onclick = () => {
        choose(Number(id));
        catalog.open = false;
        $("skillType").scrollIntoView({block:"nearest"});
      };
      results.append(button);
    }
    if (!results.childNodes.length) results.append("没有匹配的技巧");
    $("skillResults").replaceChildren(results);
  }
  catalog.ontoggle = () => { if (catalog.open) filterCatalog(); };
  $("skillSearch").oninput = filterCatalog;
  if (!marks.length) return () => {};
  const drift = db.driftIds.filter((id) => groups.has(id));
  const others = [...groups.keys()].filter((id) => !drift.includes(id));
  const box = $("skills");
  box.hidden = false;
  box.innerHTML =
    '<div class="row"><b>技巧标记</b><small>按快照计数 · 点击跳转</small></div>' +
    '<div id="skillChips" class="controls"></div>' +
    '<div class="controls skillNav"><select id="skillType" aria-label="技巧类型"></select>' +
    btn("上一条", "skillPrev") +
    '<select id="skillTime" aria-label="技巧时间"></select>' +
    btn("下一条", "skillNext") + "</div>";
  const type = $("skillType"), list = $("skillTime");
  type.add(new Option("全部技巧 · " + marks.length, 0));
  for (const id of [...drift, ...others]) {
    const caption = label(id) + " · " + groups.get(id).length;
    type.add(new Option(caption, id));
    if (!drift.includes(id)) continue;
    const chip = document.createElement("button");
    chip.textContent = caption;
    chip.dataset.skill = id;
    chip.title = "#" + id + " " + db.skills[id][1];
    chip.onclick = () => {
      if (+type.value === id) move(1);
      else choose(id);
    };
    $("skillChips").append(chip);
  }
  let pool, current = 0;
  function choose(id, seek = true) {
    type.value = id;
    pool = groups.get(id) || marks;
    for (const btn of $("skillChips").children)
      btn.setAttribute("aria-pressed", +btn.dataset.skill === id);
    list.replaceChildren(new Option("选择时间", ""));
    const fragment = document.createDocumentFragment();
    for (const f of pool)
      fragment.append(new Option(time(f.t) + "　" + label(f.dazzle_skill), f.t));
    list.append(fragment);
    if (seek) jump(pool[0].t);
  }
  function move(direction) {
    const next = direction > 0
      ? pool.find((f) => f.t > current) || pool[0]
      : pool.findLast((f) => f.t < current) || pool.at(-1);
    jump(next.t);
  }
  type.onchange = () => choose(+type.value);
  list.onchange = () => { if (list.value !== "") jump(+list.value); };
  $("skillPrev").onclick = () => move(-1);
  $("skillNext").onclick = () => move(1);
  choose(0, false);
  const badge = document.createElement("div");
  badge.id = "skillBadge";
  document.querySelector(".chart").append(badge);
  let last;
  return (t) => {
    current = t;
    const f = marks.findLast((m) => m.t <= t);
    if (last !== f || last === undefined) {
      badge.textContent = f ? label(f.dazzle_skill) + "　" + time(f.t) : "";
      last = f;
    }
    badge.hidden = !f || t - f.t >= 1200;
    const shown = pool.findLast((m) => m.t <= t);
    const value = shown ? String(shown.t) : "";
    if (list.value !== value) list.value = value;
  };
}
function setupNitro(n, jump) {
  if (!n?.rows?.length) return;
  const box = $("nitro");
  box.hidden = false;
  box.querySelector("summary").textContent =
    "氮气核对　" + n.onsets + " 次开启 · " + n.matched + " 次匹配按键";
  const notes = [
    "道具一按下 " + n.key_rises + " 次，按开启前后各 " + n.window_ms + " ms 双向唯一匹配。",
    n.unmatched_key_ms.length
      ? "未配对按键　" + n.unmatched_key_ms.map(time).join("、") + "。"
      : "",
    n.matched_next_frame_median_ms != null && n.not_observed_next_frame_median_ms != null
      ? "到下一快照的中位时间　有按键 " + n.matched_next_frame_median_ms +
        " ms，未采到 " + n.not_observed_next_frame_median_ms + " ms。" : "",
    n.use_prop_matches || n.car_tip_matches
      ? "使用道具通知 " + n.use_prop_matches + " 条，赛车特性提示 " + n.car_tip_matches +
        " 条。通知不能证明手动点击。" : "未取得可核对的道具使用与赛车特性通知。",
  ];
  box.querySelector("p").textContent = notes.filter(Boolean).join(" ");
  const statuses = {gap:"采样中断", ambiguous:"多重匹配", not_observed:"未采到"};
  const delay = (x) => x === "" ? "—" : (+x > 0 ? "+" : "") + x;
  const body = box.querySelector("tbody");
  for (const r of n.rows) {
    const tr = body.insertRow();
    const btn = document.createElement("button");
    btn.textContent = time(+r.time_ms);
    btn.onclick = () => {
      jump(+r.time_ms);
      $("play").scrollIntoView({block:"center"});
    };
    tr.insertCell().append(btn);
    const key = statuses[r.key_status] || delay(r.key_dt_ms);
    for (const s of [key, delay(r.next_frame_dt_ms), delay(r.use_prop_dt_ms),
                     delay(r.car_tip_dt_ms), r.charge || "—"]) tr.insertCell().textContent = s;
    if (r.key_status !== "matched") tr.cells[1].className = "missingKey";
  }
}
function setupComparison(g, jump) {
  const result = db.comparisons?.[g.run || g.sourceId];
  if (!result?.rows?.length) return () => {};
  const section = $("comparison"),
    rows = result.rows,
    labels = ["方向", "漂移", "侧身", "刹车"],
    split = { train: "训练场次", validation: "验证场次", test: "留出测试" };
  section.hidden = false;
  section.innerHTML =
    '<div class="compareBar"><div><b>高手与 AI 对照</b> <span class="tag">V2 · ' +
    esc(split[result.part]) +
    '</span></div><div class="controls"><select id="compareFilter" aria-label="筛选操作差异">' +
    ["全部差异", ...labels].map((s) => "<option>" + s + "</option>").join("") +
    "</select>" +
    btn("上一处", "comparePrev") +
    btn("下一处", "compareNext") +
    '</div></div><div class="compareBar"><small id="compareTime"></small><small id="compareCount"></small></div>' +
    '<table><thead><tr><th>操作</th>' +
    labels.map((s) => "<th>" + s + "</th>").join("") +
    '</tr></thead><tbody id="compareRows"></tbody></table>' +
    '<small>每 100 ms 用高手的历史操作预测下一周期。橙色表示差异，短按表示周期内按下又松开。</small>';
  const differs = (row, i) =>
    (i === 0 || row.actual[i] >= 0) && row.actual[i] !== row.ai[i];
  let targets, now = 0, last = -2;
  function filter() {
    const index = $("compareFilter").selectedIndex - 1;
    targets = rows
      .filter((r) =>
        index < 0 ? labels.some((_, i) => differs(r, i)) : differs(r, index),
      )
      .map((r) => r.t);
    $("comparePrev").disabled = $("compareNext").disabled = !targets.length;
    $("compareCount").textContent = "差异 " + targets.length + " 处";
  }
  $("compareFilter").onchange = filter;
  filter();
  $("compareNext").onclick = () => jump(targets.find((t) => t > now) ?? targets[0]);
  $("comparePrev").onclick = () => jump(targets.findLast((t) => t < now) ?? targets.at(-1));
  function label(row, i, value) {
    if (!row) return "—";
    if (i === 0) return ["左", "无", "右"][value + 1];
    if (value < 0) return "未知";
    return row.held[i - 1]
      ? ["按住", "松开", "松后再按"][value]
      : ["—", "按下", "短按"][value];
  }
  return (t) => {
    now = t;
    const index = rows.findLastIndex((r) => r.t <= t);
    const r = index >= 0 && t - rows[index].t < 200 ? rows[index] : null;
    const current = r ? index : -1;
    if (current === last) return;
    last = current;
    $("compareTime").textContent = r
      ? time(r.tick) + " 预测 → " + time(r.t) + " 快照"
      : "此处没有完整预测窗口";
    $("compareRows").innerHTML = ["actual", "ai"]
      .map(
        (source) =>
          "<tr><th>" + (source === "ai" ? "AI" : "高手") + "</th>" +
          labels.map((_, i) =>
            '<td class="' + (r && differs(r, i) ? "diff" : "") + '">' +
            label(r, i, r?.[source][i]) + "</td>"
          ).join("") + "</tr>"
      )
      .join("");
  };
}
function showReplay(g) {
  const geo = courses.get(g.map_id),
    frames = g.frames,
    last = frames.at(-1).t;
  const keys = {
    key_left: "左",
    key_right: "右",
    key_drift: "漂移",
    key_side_drift: "侧身",
    key_brake: "刹车",
    key_mini: "小喷",
    key_prop1: "道具一",
  };
  $("panel").innerHTML =
    heading(
      g.driver ? time(g.score_ms) : g.title,
      g.driver ? "车手 · " + g.driver : "",
      [
        "地图 #" + g.map_id,
        mapName(g.map_id),
        g.protocol ? "协议 " + g.protocol : "自定义轨迹",
        geo ? "有参考线" : "仅轨迹",
        ...(g.run
          ? [
              g.packets + " 个包",
              g.aligned ? "已匹配赛道" : "无赛道匹配",
              g.effects.length + " 个宠物状态",
            ]
          : []),
      ],
      replayActions(g),
    ) +
    (g.warning ? '<p class="sub">' + esc(g.warning) + "</p>" : "") +
    '<div class="stats">' +
    ["速度估计 km/h", "检查点", "相对 Y 坐标", "车辆状态"]
      .map(
        (s, i) => "<div><small>" + s + '</small><b id="v' + i + '">—</b></div>',
      )
      .join("") +
    "</div>" +
    chart(true) +
    '<div class="card"><div class="row"><div class="controls">' +
    btn("▶ 播放", "play", true) +
    btn("前一帧", "prev") +
    btn("后一帧", "next") +
    '<select aria-label="播放速度" id="rate">' +
    [0.25, 0.5, 1, 2, 4, 8, 16]
      .map(
        (k) =>
          "<option " +
          (k === 1 ? "selected" : "") +
          ' value="' +
          k +
          '">' +
          k +
          "×</option>",
      )
      .join("") +
    '</select></div><b id="readout"></b></div><input type="range" min="0" max="' +
    last +
    '" step="1" id="seek" aria-label="回放进度"><div class="row"><div class="controls" id="keys"></div><small id="frame"></small></div><div id="petstate"></div></div>' +
    '<section class="card" id="comparison" hidden></section>' +
    '<section class="card" id="skills" hidden></section>' +
    '<details class="evidence" id="nitro" hidden><summary></summary><p></p>' +
    '<small>点击时间定位。各时间差以毫秒计，空白项用 — 表示。道具通知与特性提示采用回放时钟。</small>' +
    '<div class="evidenceScroll"><table><thead><tr><th>开启时间</th><th>按键差</th>' +
    '<th>下帧差</th><th>道具通知差</th><th>赛车提示差</th><th>充能层数</th>' +
    '</tr></thead><tbody></tbody></table></div></details>' +
    '<details class="evidence" id="skillCatalog"><summary>全部技巧与状态 · ' +
    Object.keys(db.skills).length + ' 项</summary>' +
    '<p>包含竞速、道具、滑板等模式与状态。计数为本场标记快照数，中文名含暂译。点击有记录的条目定位。</p>' +
    '<input id="skillSearch" aria-label="搜索技巧" placeholder="查编号、技巧名或英文枚举">' +
    '<div id="skillResults"></div></details>' +
    (g.audit
      ? '<details class="audit" id="trainingAudit"><summary>训练数据核对</summary><p></p></details>'
      : "");
  if (g.audit) {
    const a = g.audit;
    document.querySelector("#trainingAudit p").textContent =
      [
        a.byte_exact ? "原始包重组一致" : "原始包校验未通过",
        "比赛段 " +
          a.race_frames +
          " 帧，间隔中位数 " +
          a.interval_ms[1] +
          " ms，序号中断 " +
          a.sequence_breaks +
          " 次",
        "漂移状态 " +
          a.drift_frames +
          " 帧，其中 " +
          a.drift_without_key +
          " 帧未按漂移键",
        a.checkpoint_checked
          ? "检查点一致 " + a.checkpoint_matches + " / " + a.checkpoint_checked
          : "",
        "按键仅记录采样时刻，短按可能遗漏",
      ]
        .filter(Boolean)
        .join("。") + "。";
  }
  $("save").onclick = () => {
    const { driver, ...trajectory } = g;
    save(trajectory, "trajectory-" + g.map_id);
  };
  const draw = setupPlot(geo?.lines || [], g),
    cleanup = stop;
  let t = 0,
    playing = false,
    stamp = 0,
    request = 0;
  const labels = {
    BoostCollectAutoAdding: "自动集气",
    EnhancedExtraVelocity: "加速强化",
  };
  function jumpTo(ms) {
    pause();
    t = ms;
    paint();
  }
  const updateSkill = setupSkills(frames, jumpTo);
  const updateComparison = setupComparison(g, jumpTo);
  setupNitro(g.nitro, jumpTo);
  function paint() {
    const f = sample(frames, t);
    draw(f);
    updateSkill(t);
    updateComparison(t);
    $("seek").value = t;
    $("readout").textContent = time(Math.round(t)) + " / " + time(g.score_ms);
    $("frame").textContent = f.i + 1 + " / " + frames.length + " 帧";
    const states = [
      f.state_drifting && "漂移",
      f.state_n2o && "氮气",
      f.state_mini && "小喷",
      f.state_airborne && "腾空",
    ].filter(Boolean);
    const values = [
      f.speed.toFixed(1),
      f.cp ?? "—",
      f.y.toFixed(2),
      states.join(" · ") || (f.state_drifting == null ? "—" : "行驶"),
    ];
    values.forEach((v, i) => ($("v" + i).textContent = v));
    $("keys").innerHTML =
      Object.keys(keys)
        .filter((k) => f[k] != null)
        .map(
          (k) =>
            '<span class="key ' +
            (f[k] ? "on" : "") +
            '">' +
            keys[k] +
            "</span>",
        )
        .join("") || "<small>此轨迹不含按键快照</small>";
    const active = g.effects.filter(
      (e) => e.start <= t && (e.end == null || t < e.end),
    );
    $("petstate").textContent = active.length
      ? petName(active[0].pet) +
        "　" +
        active
          .map(
            (e) =>
              (e.feature === 11
                ? "尾挂增强"
                : labels[e.effect] || "特性 " + e.feature) +
              (e.end == null ? "（结束未知）" : ""),
          )
          .join(" · ")
      : g.effects.length
        ? "当前没有匹配的宠物状态"
        : "文件未提供宠物事件";
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(request);
    $("play").textContent = "▶ 播放";
  }
  function step(now) {
    t = Math.min(last, t + (now - stamp) * Number($("rate").value));
    stamp = now;
    paint();
    if (t >= last) pause();
    else request = requestAnimationFrame(step);
  }
  $("play").onclick = () => {
    if (playing) return pause();
    if (t >= last) t = 0;
    playing = true;
    $("play").textContent = "Ⅱ 暂停";
    stamp = performance.now();
    request = requestAnimationFrame(step);
  };
  $("seek").oninput = (e) => {
    t = +e.target.value;
    paint();
  };
  for (const [id, dir] of [
    ["prev", -1],
    ["next", 1],
  ])
    $(id).onclick = () => {
      pause();
      const i = sample(frames, t).i;
      t =
        frames[
          Math.max(
            0,
            Math.min(
              frames.length - 1,
              i + (dir < 0 && frames[i].t < t ? 0 : dir),
            ),
          )
        ].t;
      paint();
    };
  stop = () => {
    cancelAnimationFrame(request);
    cleanup();
  };
  paint();
}
function validateGhost(g) {
  if (
    !g ||
    g.format !== "trajectory.v1" ||
    !Number.isInteger(g.map_id) ||
    !Array.isArray(g.frames) ||
    g.frames.length < 2 ||
    g.frames.length > 100000
  )
    throw Error("需要 trajectory.v1 文件、地图编号和至少两帧数据");
  let prev = -1;
  for (const f of g.frames) {
    if (
      !f ||
      !Number.isSafeInteger(f.t) ||
      f.t <= prev ||
      f.t > 86400000 ||
      ![f.x, f.y, f.z].every((n) => Number.isFinite(n) && Math.abs(n) < 1e7)
    )
      throw Error("请检查坐标和时间，毫秒数必须严格递增");
    prev = f.t;
  }
  if (
    g.effects != null &&
    (!Array.isArray(g.effects) ||
      g.effects.some(
        (e) =>
          !e ||
          !Number.isInteger(e.pet) ||
          !Number.isInteger(e.feature) ||
          !Number.isFinite(e.start) ||
          (e.end != null && !Number.isFinite(e.end)),
      ))
  )
    throw Error("宠物事件格式无效");
  g.title = String(g.title || "导入轨迹").slice(0, 80);
  delete g.audit;
  delete g.nitro;
  delete g.run;
  delete g.sourceId;
  delete g.driver;
  delete g.frame_count;
  delete g.warning;
  g.effects ??= [];
  if (!Number.isFinite(g.score_ms)) g.score_ms = prev;
  return g;
}
$("file").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    if (file.size > 16 * 1024 * 1024) throw Error("轨迹文件应小于 16 MiB");
    const g = validateGhost(JSON.parse(await file.text()));
    db.ghosts.unshift(g);
    switchTab("replay", g);
  } catch (err) {
    $("error").classList.remove("success");
    $("error").textContent = err.message;
    $("error").hidden = false;
    setTimeout(() => ($("error").hidden = true), 5000);
  } finally {
    e.target.value = "";
  }
};
if (db.snapshot?.resources)
  document.querySelector(".status").append(" · " + db.snapshot.resources);
switchTab(
  location.hash === "#car" && cars.length
    ? "car"
    : ["#replay", "#upload", "#dataset"].includes(location.hash) || !maps.length
      ? "replay"
      : "map",
);
initializeImports();
