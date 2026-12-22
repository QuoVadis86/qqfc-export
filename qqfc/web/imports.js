"use strict";
async function readAPI(url, options) {
  let response;
  try {
    response = await fetch(url, { cache: "no-store", ...options });
  } catch {
    throw Error("无法连接本机解析服务，请检查服务是否正在运行。");
  }
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("当前页面不支持影子解析，请重启本机预览服务。");
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "无法完成解析");
  return result;
}

function replayActions(ghost) {
  const saveJSON = btn("导出轨迹 ↓", "save");
  if (!ghost.run) return saveJSON;
  const base = "/api/runs/" + ghost.run + "/";
  return (
    '<div class="controls downloads">' +
    saveJSON +
    '<a class="action" id="raceCSV" href="' +
    base +
    'race_frames.csv" download>比赛 CSV ↓</a>' +
    '<a class="action primary" id="archive" href="' +
    base +
    'analysis.zip" download>分析包 ZIP ↓</a></div>'
  );
}

function initializeImports() {
  const dialog = $("importer"),
    zone = $("dropZone"),
    input = $("source"),
    submit = $("parse"),
    status = $("importStatus");
  let local =
    location.protocol === "http:" &&
    ["127.0.0.1", "localhost"].includes(location.hostname);
  let file = null,
    kind = "",
    busy = false;
  function choose(value) {
    if (busy) return;
    file = null;
    submit.disabled = true;
    status.textContent = "";
    status.className = "";
    $("sourceName").textContent = value?.name || "点击选择或拖放文件";
    $("sourceInfo").textContent = "REP · PNG · JPG　最多 32 MiB";
    if (!value) return;
    kind = /\.rep$/i.test(value.name)
      ? "rep"
      : /\.(?:png|jpe?g)$/i.test(value.name)
        ? "poster"
        : "";
    if (!kind || !value.size || value.size > 32 * 1024 ** 2) {
      status.className = "problem";
      status.textContent = kind
        ? "文件为空或超过 32 MiB，请重新选择。"
        : "请选择 REP、PNG 或 JPG 文件。轨迹 JSON 请在影子回放页导入。";
      return;
    }
    file = value;
    $("sourceInfo").textContent =
      (kind === "poster" ? "官方分享图" : "本地影子") +
      " · " +
      fmt(value.size / 1024) +
      " KiB · 点击更换";
    submit.disabled = false;
  }
  function open() {
    if (!local) {
      $("localLink").hidden = false;
      submit.hidden = true;
      zone.disabled = true;
      status.textContent = "当前页面仅供浏览。请通过本机解析服务上传影子。";
    } else choose(null);
    if (!dialog.open) dialog.showModal();
  }
  $("importReplay").onclick = open;
  $("closeImport").onclick = () => dialog.close();
  dialog.oncancel = (e) => {
    if (busy) e.preventDefault();
  };
  zone.onclick = () => input.click();
  input.onchange = () => {
    choose(input.files[0]);
    input.value = "";
  };
  dialog.onpaste = (e) => {
    if (local && e.clipboardData.files.length) {
      e.preventDefault();
      choose(e.clipboardData.files[0]);
    }
  };
  document.addEventListener("dragover", (e) => {
    if (e.dataTransfer.types.includes("Files")) e.preventDefault();
  });
  document.addEventListener("drop", (e) => {
    if (!e.dataTransfer.files.length) return;
    e.preventDefault();
    zone.classList.remove("hover");
    if (busy) return;
    if (!dialog.open) open();
    if (local) choose(e.dataTransfer.files[0]);
  });
  zone.ondragenter = () => zone.classList.add("hover");
  zone.ondragleave = () => zone.classList.remove("hover");

  function showEntry(entry) {
    const old = db.ghosts.findIndex(
      (g) => g.run === entry.run || g.sourceId === entry.run,
    );
    if (old >= 0) db.ghosts.splice(old, 1);
    db.ghosts.unshift(entry);
  }
  submit.onclick = async () => {
    if (!file || busy || !local) return;
    busy = submit.disabled = zone.disabled = $("closeImport").disabled = true;
    status.className = "";
    status.textContent =
      kind === "poster"
        ? "正在识别二维码并获取录像…"
        : "正在解析数据包、匹配赛道并检查轨迹…";
    submit.textContent = "解析中…";
    try {
      const { entry, reused } = await readAPI("/api/import/" + kind, {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-QQFC-Import": "1",
        },
        body: file,
      });
      showEntry(entry);
      await switchTab("replay", entry);
      if (!entry.frames)
        throw Error("结果已保存，轨迹加载失败。请刷新后重试。");
      dialog.close();
      file = null;
      location.hash = "replay";
      const notice = $("error");
      notice.classList.add("success");
      notice.textContent =
        (reused ? "已打开本机已有结果" : "解析完成") +
        " · " +
        entry.frame_count +
        " 帧 · " +
        entry.packets +
        " 个包";
      notice.hidden = false;
      setTimeout(() => (notice.hidden = true), 3500);
    } catch (error) {
      status.className = "problem";
      status.textContent = error.message;
    } finally {
      busy = zone.disabled = $("closeImport").disabled = false;
      submit.disabled = !file;
      submit.textContent = "一键解析";
    }
  };
  if (location.hash === "#upload") open();
  window.addEventListener("hashchange", () => {
    if (location.hash === "#upload" && !busy) open();
    if (location.hash === "#replay" && tab !== "replay") switchTab("replay");
  });
  if (!local) return;
  readAPI("/api/runs")
    .then((entries) => {
      if (!entries.length) return;
      const added = entries.filter(
        (entry) => !db.ghosts.some((g) => g.run === entry.run),
      );
      if (!added.length) return;
      const wasFirst = selected.replay === db.ghosts[0];
      for (const entry of added.reverse()) showEntry(entry);
      if (
        tab === "replay" &&
        (!selected.replay ||
          wasFirst ||
          !db.ghosts.includes(selected.replay)) &&
        !$("search").value
      ) {
        switchTab("replay", db.ghosts[0]);
      } else {
        if (!db.ghosts.includes(selected.replay))
          selected.replay = db.ghosts[0];
        showList();
        if (tab === "map" || tab === "pet") display();
      }
    })
    .catch((error) => {
      if (location.port === "8741") {
        local = false;
        $("localLink").href = "http://127.0.0.1:8742/#upload";
        if (dialog.open && !busy) open();
      }
      if (tab === "replay") $("asideTip").textContent = error.message;
    });
}
