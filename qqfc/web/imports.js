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

async function openDataset() {
  const modal = $("dataset"),
    info = $("datasetInfo"),
    groups = $("datasetGroups");
  if (!modal.open) modal.showModal();
  groups.replaceChildren();
  $("saveDataset").hidden = true;
  info.textContent = "正在按比赛内容去重并检查采样…";
  if (location.protocol === "file:") {
    info.textContent = "请通过本机解析服务查看训练样本。";
    return;
  }
  try {
    const report = await readAPI("/api/dataset");
    const skip = report.excluded;
    const coverage = document.createElement("div");
    coverage.className = "coverage";
    coverage.textContent =
      "跨图试验　同协议、同模式下达到首批目标的赛道最多 " +
      report.compatible_maps +
      " 张，建议先凑齐 " +
      report.target_maps +
      " 张，留一整张图做测试。";
    groups.append(coverage);
    info.textContent =
      "共 " +
      report.total +
      " 份导出 · 独立场次 " +
      report.unique +
      " · 重复 " +
      (skip.duplicate || 0) +
      " · 示例 " +
      (skip.example || 0) +
      " · 待检查 " +
      ((skip.invalid || 0) + (skip.incomplete || 0)) +
      "。按赛道、协议与模式分组，首批建议每组 " +
      report.target_runs +
      " 场、至少 " +
      report.target_players +
      " 位车手。数量仅用于试验规划。";
    for (const g of report.groups) {
      const card = document.createElement("section");
      card.className = "card";
      function line(tag, value) {
        const node = document.createElement(tag);
        node.textContent = value;
        card.append(node);
      }
      line(
        "h3",
        mapName(g.map_id) +
          "　" +
          g.runs +
          " 场 · " +
          g.players +
          " 位已识别车手",
      );
      line(
        "small",
        "地图 #" +
          g.map_id +
          "　协议 " +
          g.protocol +
          "　模式 " +
          g.mode.join("/") +
          "　" +
          time(g.fastest_ms) +
          (g.slowest_ms !== g.fastest_ms ? " – " + time(g.slowest_ms) : ""),
      );
      const progress = document.createElement("progress");
      progress.max = report.target_runs;
      progress.value = Math.min(g.runs, report.target_runs);
      progress.setAttribute("aria-label", "首批独立场次");
      card.append(progress);
      const need = [
        g.pilot_runs_needed && g.pilot_runs_needed + " 场独立录像",
        g.pilot_players_needed && g.pilot_players_needed + " 位新车手",
      ].filter(Boolean);
      line(
        "strong",
        need.length
          ? "还需 " + need.join("，其中至少 ")
          : "已达到试验数量目标，待按车手划分并复核配置",
      );
      line(
        "p",
        fmt(g.frames) +
          " 帧 · " +
          fmt(g.switches) +
          " 次方向变化 · 采样间隔中位数 " +
          g.interval_ms +
          " ms · 已对齐赛道 " +
          g.aligned_runs +
          "/" +
          g.runs +
          " 场",
      );
      line(
        "p",
        "车型 " +
          Object.keys(g.cars).length +
          " 种 · 车型未知 " +
          g.unknown_cars +
          " 场 · 车手未知 " +
          g.unknown_players +
          " 场 · 单人最多 " +
          g.most_runs_per_player +
          " 场",
      );
      line(
        "small",
        "技巧标记　" +
          [21, 22, 68, 66, 84, 23]
            .map((id) => db.skills[id][0] + " " + (g.skills[id] || 0))
            .join("　"),
      );
      groups.append(card);
    }
    if (!report.groups.length)
      groups.append("暂无通过检查的真实影子。请上传完整的单人比赛记录。");
    $("saveDataset").onclick = () => save(report, "training-inventory");
    $("saveDataset").hidden = false;
  } catch (error) {
    info.textContent = error.message;
  }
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
  let files = [],
    cancelled = false,
    busy = false;
  function formatOf(file) {
    return /\.rep$/i.test(file.name)
      ? "rep"
      : /\.(?:png|jpe?g)$/i.test(file.name)
        ? "poster"
        : "";
  }
  function choose(value) {
    if (busy) return;
    files = Array.from(value || []);
    $("batchReport").hidden = $("batchErrors").hidden = true;
    $("batchErrors").replaceChildren();
    submit.disabled = true;
    status.textContent = "";
    status.className = "";
    const file = files[0];
    $("sourceName").textContent =
      files.length > 1
        ? "已选择 " + files.length + " 个文件"
        : file?.name || "点击选择或拖放文件";
    $("sourceInfo").textContent = "REP · PNG · JPG　每份最多 32 MiB";
    if (!file) return;
    if (files.length > 1) {
      submit.disabled = false;
      $("sourceInfo").textContent = "依次处理，单个失败会继续下一份";
      return;
    }
    const kind = formatOf(file);
    if (!kind || !file.size || file.size > 32 * 1024 ** 2) {
      status.className = "problem";
      status.textContent = kind
        ? "文件为空或超过 32 MiB，请重新选择。"
        : "请选择 REP、PNG 或 JPG 文件。轨迹 JSON 请在影子回放页导入。";
      return;
    }
    $("sourceInfo").textContent =
      (kind === "poster" ? "官方分享图" : "本地影子") +
      " · " +
      fmt(file.size / 1024) +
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
  $("stopBatch").onclick = () => {
    cancelled = true;
    $("stopBatch").disabled = true;
  };
  $("batchReport").onclick = () => {
    dialog.close();
    openDataset();
  };
  $("closeDataset").onclick = () => $("dataset").close();
  $("addDataset").onclick = () => {
    $("dataset").close();
    open();
  };
  $("closeImport").onclick = () => dialog.close();
  dialog.oncancel = (e) => {
    if (busy) e.preventDefault();
  };
  zone.onclick = () => input.click();
  input.onchange = () => {
    choose(input.files);
    input.value = "";
  };
  dialog.onpaste = (e) => {
    if (local && e.clipboardData.files.length) {
      e.preventDefault();
      choose(e.clipboardData.files);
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
    if ($("dataset").open) $("dataset").close();
    if (!dialog.open) open();
    if (local) choose(e.dataTransfer.files);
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
  async function send(file) {
    const kind = formatOf(file);
    if (!kind || !file.size || file.size > 32 * 1024 ** 2)
      throw Error("格式不支持、文件为空或超过 32 MiB");
    return readAPI("/api/import/" + kind, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-QQFC-Import": "1",
      },
      body: file,
    });
  }
  async function batch() {
    cancelled = false;
    $("stopBatch").hidden = $("stopBatch").disabled = false;
    let added = 0,
      reused = 0,
      failed = 0,
      last;
    for (const [i, file] of files.entries()) {
      if (cancelled) break;
      status.textContent =
        "正在处理 " +
        (i + 1) +
        " / " +
        files.length +
        " · 已新增 " +
        added +
        " · 已有 " +
        reused +
        " · 失败 " +
        failed;
      try {
        const result = await send(file);
        showEntry(result.entry);
        last = result.entry;
        if (result.reused) reused++;
        else added++;
      } catch (error) {
        failed++;
        const line = document.createElement("p");
        line.textContent = file.name + " · " + error.message;
        $("batchErrors").append(line);
        $("batchErrors").hidden = false;
      }
    }
    status.textContent =
      "新增 " +
      added +
      " · 已有 " +
      reused +
      " · 失败 " +
      failed +
      " · 未处理 " +
      (files.length - added - reused - failed);
    files = [];
    $("batchReport").hidden = !last;
    $("sourceName").textContent = "继续选择文件";
    $("sourceInfo").textContent = "再次上传相同 REP 会复用已有结果";
    if (last) await switchTab("replay", last);
  }
  submit.onclick = async () => {
    if (!files.length || busy || !local) return;
    busy = submit.disabled = zone.disabled = $("closeImport").disabled = true;
    status.className = "";
    status.textContent =
      formatOf(files[0]) === "poster"
        ? "正在识别二维码并获取录像…"
        : "正在解析数据包、匹配赛道并检查轨迹…";
    submit.textContent = "解析中…";
    try {
      if (files.length > 1) return await batch();
      const { entry, reused } = await send(files[0]);
      showEntry(entry);
      await switchTab("replay", entry);
      if (!entry.frames)
        throw Error("结果已保存，轨迹加载失败。请刷新后重试。");
      dialog.close();
      files = [];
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
      $("stopBatch").hidden = true;
      submit.disabled = !files.length;
      submit.textContent = "一键解析";
    }
  };
  if (location.hash === "#upload") open();
  if (location.hash === "#dataset") openDataset();
  window.addEventListener("hashchange", () => {
    if (location.hash === "#dataset" && !busy) {
      dialog.close();
      openDataset();
    }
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
