// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"use strict";
(() => {
  const root = document.getElementById("report-center");
  if (!root) return;
  const $ = (id) => root.querySelector("#rc-" + id);
  const state = {
    assets: [],
    catalog: [],
    combinations: {},
    jobs: [],
    timer: null,
    cutoffEdited: false,
    observations: [],
    batchResults: null,
  };
  const labels = {
    queued: "待生成",
    generating: "生成中",
    failed: "生成失败",
    draft: "待复核",
    published: "已完成",
  };
  const title = (id) => state.catalog.find((v) => v.id === id)?.title || id;
  const message = (value, error = false) => {
    $("message").textContent = value;
    $("message").className = error ? "error" : "";
  };
  const node = (tag, value) => {
    const item = document.createElement(tag);
    if (value !== undefined) item.textContent = value;
    return item;
  };
  const display = (value) =>
    value == null
      ? "—"
      : typeof value === "boolean"
        ? value
          ? "是"
          : "否"
        : typeof value === "object"
          ? JSON.stringify(value)
          : String(value);
  async function api(path, body) {
    const options =
      body === undefined
        ? {}
        : body instanceof FormData
          ? { method: "POST", body }
          : {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            };
    const response = await fetch(
      "/api/report-center/" + path.replace(/^deliverables\//, ""),
      options,
    );
    if (response.status === 401) {
      location.href = "/um/login";
      throw new Error("请先登录");
    }
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || "请求失败");
    return result;
  }
  function tab(name) {
    root
      .querySelectorAll("[data-tab]")
      .forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    root
      .querySelectorAll(".rc-pane")
      .forEach((p) => (p.hidden = p.id !== "rc-" + name));
  }
  root
    .querySelectorAll("[data-tab]")
    .forEach((b) => (b.onclick = () => tab(b.dataset.tab)));
  function checks(container, values, selected) {
    container.replaceChildren();
    const groups = new Map();
    if (container === $("deliverables")) {
      ["台账", "巡检与周期报告", "专项报告"].forEach((name) => {
        const group = node("details");
        group.open = true;
        group.append(node("summary", name));
        container.append(group);
        groups.set(name, group);
      });
    }
    values.forEach((value) => {
      const label = node("label");
      const input = node("input");
      input.type = "checkbox";
      input.value = value.id;
      input.checked = selected.includes(value.id);
      label.append(input, node("span", value.title));
      const category = /^D0[1-7]$/.test(value.id)
        ? "台账"
        : [
              "RUN",
              "D08",
              "D09",
              "D10",
              "D11",
              "D12",
              "D13",
              "D18",
              "D22",
            ].includes(value.id)
          ? "巡检与周期报告"
          : "专项报告";
      (groups.get(category) || container).append(label);
    });
  }
  const checked = (container) =>
    [...container.querySelectorAll("input:checked")].map((i) => i.value);
  function selectedDeliverables() {
    if (!checked($("runs")).length) return checked($("deliverables"));
    if (!$("attach-monitor").checked) return ["RUN"];
    return ["RUN", $("period").value === "week" ? "D08" : "D09"];
  }
  function updatePeriodVisibility() {
    const choice = $("combination").value;
    const hide = choice === "register" || (choice === "run" && !$("attach-monitor").checked);
    $("period").closest("label").hidden = hide;
    $("date").closest("label").hidden = hide;
  }
  function sheets() {
    const names = [
      ...new Set(
        state.catalog
          .filter((v) => selectedDeliverables().includes(v.id))
          .flatMap((v) => v.sheets),
      ),
    ];
    checks(
      $("sheets"),
      names.map((name) => ({ id: name, title: name })),
      [],
    );
  }
  function combination() {
    const choice = $("combination").value;
    updatePeriodVisibility();
    $("monitor-hint").hidden = choice !== "monitor";
    $("run-scope").hidden = choice === "monitor";
    if (choice === "monitor") {
      $("period").value = "week";
      $("runs").querySelectorAll("input:checked").forEach((input) => { input.checked = false; });
      updateResultSelection();
    }
    if (choice === "custom") return;
    const selected =
      choice === "run" ? ["RUN"] : state.combinations[choice] || [];
    $("deliverables")
      .querySelectorAll("input")
      .forEach((i) => (i.checked = selected.includes(i.value)));
    $("deliverables")
      .querySelectorAll("details")
      .forEach((group) => {
        group.open = Boolean(group.querySelector("input:checked"));
        [...group.querySelectorAll(":scope > label")]
          .sort(
            (left, right) =>
              Number(right.querySelector("input").checked) -
              Number(left.querySelector("input").checked),
          )
          .forEach((label) => group.append(label));
      });
    if (["week", "month", "quarter", "year"].includes(choice))
      $("period").value = choice;
    sheets();
  }
  function reportStyle(action) {
    const ids = selectedDeliverables().slice().sort();
    if (!ids.length) return message("请先选择报告类型和交付物", true);
    const key = "dbpulse.report.style.v1." + JSON.stringify([$("combination").value, ids]);
    const formats = [...root.querySelectorAll("input[name=format]")];
    try {
      if (action === "remove") {
        localStorage.removeItem(key);
        return message("已移除此类型的模板，当前选项保持不变");
      }
      if (action === "save") {
        const selected = formats.filter(i => i.checked).map(i => i.value);
        if (!selected.length) return message("请至少选择一种文件格式", true);
        localStorage.setItem(key, JSON.stringify({
          formats: selected, sheets: checked($("sheets")), layout: $("layout").value,
        }));
        return message("已保存当前报告类型和交付物组合的模板");
      }
      const value = JSON.parse(localStorage.getItem(key));
      if (!value) return message("当前报告类型和交付物组合尚未保存模板", true);
      const boxes = [...$("sheets").querySelectorAll("input")];
      if (!Array.isArray(value.formats) || !value.formats.length ||
          !value.formats.every(f => formats.some(i => i.value === f)) ||
          !Array.isArray(value.sheets) || !value.sheets.every(s => boxes.some(i => i.value === s)) ||
          ![...$("layout").options].some(i => i.value === value.layout))
        return message("模板与当前导出选项不兼容，请重新保存", true);
      formats.forEach(i => { i.checked = value.formats.includes(i.value); });
      boxes.forEach(i => { i.checked = value.sheets.includes(i.value); });
      $("layout").value = value.layout;
      message("已套用模板，数据源与时间范围保持不变");
    } catch {
      message("无法访问模板，请检查浏览器存储设置或移除损坏的模板", true);
    }
  }
  for (const action of ["save", "use", "remove"])
    $(action + "-style").onclick = () => reportStyle(action);

  function options() {
    if (!state.cutoffEdited)
      $("cutoff").value = new Date(
        Date.now() - new Date().getTimezoneOffset() * 60000,
      )
        .toISOString()
        .slice(0, 19);
    const runIds = checked($("runs"));
    if (state.batchResults && !runIds.length) throw new Error("请勾选本批次需要导出的巡检结果");
    if (runIds.length > 30) throw new Error("每次最多选择 30 条巡检结果，请分次导出");
    const explicit = runIds.length > 0;
    return {
      source_ids: explicit
        ? [...new Set(state.observations.filter((r) => runIds.includes(r.id)).map((r) => r.asset_id))]
        : checked($("assets")),
      split_sources: !explicit && $("split-sources").checked,
      ...(!explicit ? {} : { run_ids: runIds, split_runs: $("split-runs").checked }),
      deliverables: selectedDeliverables(),
      period: $("period").value,
      date: $("date").value,
      cutoff: state.cutoffEdited
        ? new Date($("cutoff").value).toISOString()
        : undefined,
      formats: [...root.querySelectorAll("input[name=format]:checked")].map(
        (i) => i.value,
      ),
      workflow_ids: $("event").value ? [$("event").value] : [],
      sheets: checked($("sheets")),
      layout: $("layout").value,
      previous_id: $("previous").value || undefined,
      reason: $("reason").value,
    };
  }
  function table(container, headers, rows) {
    const wrapper = node("div");
    wrapper.className = "rc-table-wrap";
    const table = node("table");
    const head = node("tr");
    headers.forEach((h) => head.append(node("th", h)));
    const thead = node("thead");
    thead.append(head);
    table.append(thead);
    const body = node("tbody");
    rows.forEach((values) => {
      const tr = node("tr");
      values.forEach((value) => {
        const td = node("td");
        td.append(value instanceof Node ? value : node("span", display(value)));
        tr.append(td);
      });
      body.append(tr);
    });
    if (!rows.length) {
      const td = node("td", "暂无记录");
      td.colSpan = headers.length;
      const tr = node("tr");
      tr.append(td);
      body.append(tr);
    }
    table.append(body);
    wrapper.append(table);
    container.replaceChildren(wrapper);
  }
  function button(label, action) {
    const b = node("button", label);
    b.type = "button";
    b.onclick = async () => {
      b.disabled = true;
      try {
        await action();
      } catch (error) {
        message(error.message, true);
      } finally {
        b.disabled = false;
      }
    };
    return b;
  }
  function downloadLink(job, artifact) {
    const a = node("a", artifact ? artifact.name : "下载交付包");
    a.href =
      "/api/report-center/" +
      encodeURIComponent(job.id) +
      "/download" +
      (artifact
        ? "?artifact_id=" + encodeURIComponent(artifact.artifact_id)
        : "");
    return a;
  }
  function revision(job) {
    $("previous").value = job.id;
    $("reason").value = "";
    $("reason").closest("details").open = true;
    $("revision-label").textContent = "修订报告 " + job.report_id;
    $("period").value = job.request.period;
    $("date").value = job.request.date;
    $("combination").value = "custom";
    $("layout").value = job.request.layout || "separate";
    $("event").value = job.request.workflow_ids?.[0] || "";
    $("assets")
      .querySelectorAll("input")
      .forEach(
        (i) =>
          (i.checked = (
            job.source_ids ||
            job.request.source_ids ||
            job.request.asset_ids
          ).includes(i.value)),
      );
    $("deliverables")
      .querySelectorAll("input")
      .forEach((i) => (i.checked = job.request.deliverables.includes(i.value)));
    sheets();
    tab("generate");
  }
  function renderJobs() {
    const search = $("archive-filter").value.toLowerCase();
    const jobs = state.jobs.filter((j) =>
      JSON.stringify([
        j.report_id,
        j.request.date,
        j.request.deliverables.map(title),
      ])
        .toLowerCase()
        .includes(search),
    );
    table(
      $("archive-list"),
      ["报告 / 周期", "交付物", "状态", "文件与操作"],
      jobs.map((job) => {
        const actions = node("div");
        if (["queued", "generating", "failed"].includes(job.state))
          actions.append(
            button("重试中断任务", async () => {
              await api("deliverables/jobs/" + job.id + "/retry", {});
              await refresh();
            }),
          );
        if (job.artifacts.length) {
          const details = node("details");
          details.append(node("summary", "文件、摘要与签名"));
          job.artifacts.forEach((artifact) => {
            const line = node("div");
            line.append(
              downloadLink(job, artifact),
              node("code", artifact.sha256),
            );
            details.append(line);
          });
          details.append(
            node("p", "签名公钥指纹"),
            node("code", job.manifest.key_id),
          );
          actions.append(downloadLink(job));
          if (!job.request.history_export)
            actions.append(button("生成修订版", () => revision(job)));
          actions.append(
            button("校验", () => {
              $("verify-job").value = job.id;
              verifyArtifacts();
              tab("verify");
            }),
            details,
          );
        }
        return [
          job.report_id + " / v" + job.revision + " / " + job.request.date,
          job.request.deliverables.map(title).join("、"),
          (labels[job.state] || job.state) +
            (job.error ? " · " + job.error : ""),
          actions,
        ];
      }),
    );
    const selected = $("verify-job").value;
    $("verify-job").replaceChildren(node("option", "请选择报告"));
    $("verify-job").firstChild.value = "";
    state.jobs
      .filter((j) => j.artifacts.length)
      .forEach((j) => {
        const o = node(
          "option",
          j.report_id + " / v" + j.revision + " / " + j.request.date,
        );
        o.value = j.id;
        $("verify-job").append(o);
      });
    $("verify-job").value = selected;
    verifyArtifacts();
  }
  function verifyArtifacts() {
    const job = state.jobs.find((j) => j.id === $("verify-job").value);
    $("verify-artifact").replaceChildren();
    const o = node("option", "自动识别水印或交付包");
    o.value = "";
    $("verify-artifact").append(o);
    (job?.artifacts || []).forEach((a) => {
      const option = node("option", a.name);
      option.value = a.artifact_id;
      $("verify-artifact").append(option);
    });
  }
  async function refresh() {
    const data = await api("deliverables/jobs");
    state.jobs = data.jobs;
    renderJobs();
    clearTimeout(state.timer);
    if (
      active() &&
      state.jobs.some((j) => ["queued", "generating"].includes(j.state))
    )
      state.timer = setTimeout(
        () => refresh().catch((e) => message(e.message, true)),
        5000,
      );
  }
  $("combination").onchange = () => {
    if (checked($("runs")).length && $("combination").value !== "run") renderResults([]);
    combination();
  };
  $("attach-monitor").onchange = () => {
    updateResultSelection();
    sheets();
  };
  $("period").onchange = () => {
    if (checked($("runs")).length) {
      sheets();
    } else if ($("combination").value !== "monitor") {
      $("combination").value = $("period").value;
      combination();
    }
  };
  $("cutoff").onchange = () => {
    state.cutoffEdited = true;
  };
  $("deliverables").onchange = () => {
    if (checked($("runs")).length) renderResults([]);
    $("combination").value = "custom";
    combination();
    sheets();
  };
  $("asset-filter").oninput = () => {
    const query = $("asset-filter").value.toLowerCase();
    $("assets")
      .querySelectorAll("label")
      .forEach(
        (l) => (l.hidden = !l.textContent.toLowerCase().includes(query)),
      );
  };
  $("archive-filter").oninput = renderJobs;
  $("verify-job").onchange = verifyArtifacts;

  $("preview").onclick = async () => {
    try {
      const data = await api("deliverables/preview", options());
      const stats = node("div");
      stats.className = "rc-stats";
      const labels = {
        assets: "资产",
        runs: "巡检批次",
        monitor_samples: "已保存监控样本",
        monitor_detail_rows: "监控明细行",
        checks: "检查结果",
        uncollected_days: "缺采集天数",
        workflows: "服务记录",
        open_issues: "未结整改记录",
      };
      Object.entries(data.coverage).forEach(([k, v]) => {
        const item = node("div", labels[k] || k);
        item.append(node("strong", v));
        stats.append(item);
      });
      const monitor = data.monitoring;
      const notes = [monitor?.status, monitor?.detail_truncated ? `监控明细仅包含最近 ${monitor.detail_limit} 条样本，汇总包含周期内留存的全部样本。` : ""].filter(Boolean);
      $("preview-result").replaceChildren(stats, ...notes.map((note) => node("p", note)));
      message("覆盖预览已生成，缺失证据将在报告中保留状态");
    } catch (e) {
      message(e.message, true);
    }
  };
  $("form").onsubmit = async (event) => {
    event.preventDefault();
    const b = event.submitter;
    b.disabled = true;
    try {
      const result = await api("deliverables/jobs", options());
      message("已创建报告任务 " + result.job.id);
      $("previous").value = "";
      $("revision-label").textContent = "";
      await refresh();
      tab("archive");
    } catch (e) {
      message(e.message, true);
    } finally {
      b.disabled = false;
    }
  };
  $("verify-form").onsubmit = async (event) => {
    event.preventDefault();
    const b = event.submitter;
    b.disabled = true;
    try {
      const data = new FormData();
      data.append("job_id", $("verify-job").value);
      data.append("artifact_id", $("verify-artifact").value);
      data.append("file", $("file").files[0]);
      const { result } = await api("deliverables/verify", data);
      const card = node("div");
      card.className = "rc-card";
      card.append(node("h2", result.message));
      const dl = node("dl");
      [
        ["文件SHA-256", result.sha256],
        ["归档原件匹配", result.matches_original],
        ["签名验证", result.signature_valid],
        ["报告版本", result.revision],
        ["文件签发状态", labels[result.signed_state || result.state]],
        ["后续发布版本", result.superseded_by?.revision],
        ["水印匹配", result.watermark_matches],
        ["内容差异数", result.total],
        ["比对说明", result.diff_reason],
      ].forEach(([k, v]) => {
        dl.append(node("dt", k), node("dd", display(v)));
      });
      card.append(dl);
      $("verify-result").replaceChildren(card);
      if (result.differences?.length) {
        const diff = node("div");
        table(
          diff,
          ["位置", "原值", "当前值"],
          result.differences.map((v) => [v.位置, v.原值, v.当前值]),
        );
        card.append(diff);
      }
    } catch (e) {
      message(e.message, true);
    } finally {
      b.disabled = false;
    }
  };
  async function init() {
    const local = new Date(
      Date.now() - new Date().getTimezoneOffset() * 60000,
    ).toISOString();
    $("date").value = local.slice(0, 10);
    $("cutoff").value = local.slice(0, 19);
    const [catalog, assets, observations, workflows] = await Promise.all([
      api("deliverables/catalog"),
      api("sources"),
      api("deliverables/observations"),
      api("events"),
    ]);
    state.catalog = catalog.deliverables;
    state.combinations = catalog.combinations;
    $("event").replaceChildren(new Option("本周期相关事件", ""));
    $("cluster").replaceChildren(new Option("选择集群", ""));
    state.assets = assets.sources.map((source) => ({
      id: source.id,
      payload: source,
    }));
    state.observations = observations.observations;
    state.eventFields = workflows.fields;
    state.eventLabels = workflows.labels;
    (assets.clusters || []).forEach((cluster) => {
      const option = node("option", cluster.name);
      option.value = JSON.stringify(cluster.source_ids);
      $("cluster").append(option);
    });
    $("cluster").hidden = !(assets.clusters || []).length;
    $("expand-cluster").hidden = !(assets.clusters || []).length;
    workflows.records.forEach((record) => {
      const option = node("option", record.payload.title + " / " + record.id);
      option.value = record.id;
      $("event").append(option);
    });
    const query = new URLSearchParams(location.search);
    const monitoring = query.get("mode") === "monitor";
    checks(
      $("assets"),
      state.assets.map((a) => ({
        id: a.id,
        title: [
          a.payload.asset_name,
          a.payload.system,
          a.payload.project_id,
          a.payload.db_type,
          a.payload.database,
          a.payload.environment,
          ...(a.payload.tags || []),
        ]
          .filter(Boolean)
          .join(" · "),
      })),
      monitoring && query.has("source_id") ? [query.get("source_id")] : [],
    );
    checks(
      $("deliverables"),
      state.catalog.map((d) => ({ id: d.id, title: d.title })),
      [],
    );
    if (monitoring) $("combination").value = "monitor";
    combination();
    if (query.has("batch_id")) {
      await selectBatchResults(query.get("batch_id"));
    } else {
      renderResults(query.has("run_id") ? [query.get("run_id")] : []);
    }
    if (!state.assets.length) message("请在资产台账中添加数据源");
    updateSelection();
    await refresh();
  }
  window.addEventListener("pagehide", () => clearTimeout(state.timer));

  function updateSelection() {
    $("selected-count").textContent = "已选 " + checked($("assets")).length;
  }
  $("assets").addEventListener("change", updateSelection);
  $("select-visible").onclick = () => {
    $("assets")
      .querySelectorAll("label:not([hidden]) input")
      .forEach((input) => (input.checked = true));
    updateSelection();
  };
  $("clear").onclick = () => {
    $("assets")
      .querySelectorAll("input")
      .forEach((input) => (input.checked = false));
    updateSelection();
  };
  $("expand-cluster").onclick = () => {
    const ids = JSON.parse($("cluster").value || "[]");
    $("assets")
      .querySelectorAll("input")
      .forEach((input) => {
        if (ids.includes(input.value)) input.checked = true;
      });
    updateSelection();
  };
  $("refresh").onclick = () => {
    const source_ids = checked($("assets"));
    initialization = null;
    window.initReportCenterPage({ source_ids });
  };
  function eventFields() {
    $("event-fields").replaceChildren();
    [
      ...new Set([
        ...(state.eventFields?.[$("event-key").value] || []),
        "verification_reference",
      ]),
    ].forEach((key) => {
      const label = node("label", state.eventLabels?.[key] || key);
      const isTime =
        key.endsWith("_at") ||
        ["restore_started", "restore_finished"].includes(key);
      const input = node(
        isTime || key.endsWith("_minutes") || key === "deadline"
          ? "input"
          : "textarea",
      );
      if (isTime) input.type = "datetime-local";
      else if (key.endsWith("_minutes")) {
        input.type = "number";
        input.min = "0";
      } else if (key === "deadline") input.type = "date";
      else input.rows = 2;
      input.dataset.field = key;
      label.append(input);
      $("event-fields").append(label);
    });
  }
  $("event-key").onchange = eventFields;
  $("event-cancel").onclick = () => $("event-dialog").close();
  $("add-event").onclick = () => {
    $("event-source").replaceChildren();
    state.assets
      .filter((asset) => checked($("assets")).includes(asset.id))
      .forEach((asset) => {
        const option = node("option", asset.payload.asset_name);
        option.value = asset.id;
        $("event-source").append(option);
      });
    eventFields();
    $("event-dialog").showModal();
  };
  $("event-form").onsubmit = async (event) => {
    event.preventDefault();
    try {
      const details = Object.fromEntries(
        [...$("event-fields").querySelectorAll("[data-field]")]
          .filter((input) => input.value.trim())
          .map((input) => [
            input.dataset.field,
            input.type === "datetime-local"
              ? new Date(input.value).toISOString()
              : input.type === "number"
                ? Number(input.value)
                : input.value.trim(),
          ]),
      );
      details.major_incident = $("event-major").checked;
      const data = await api("events", {
        source_id: $("event-source").value,
        key: $("event-key").value,
        title: $("event-title").value,
        state: $("event-state").value,
        details,
      });
      const option = node("option", data.record.payload.title);
      option.value = data.record.id;
      $("event").append(option);
      $("event").value = option.value;
      $("event-dialog").close();
      message("事件资料已保存");
    } catch (error) {
      message(error.message, true);
    }
  };

  function filterResults() {
    const query = $("run-filter").value.trim().toLowerCase();
    $("runs").querySelectorAll("label").forEach((label) => {
      label.hidden = !label.textContent.toLowerCase().includes(query);
    });
  }

  function updateResultSelection() {
    const ids = checked($("runs"));
    $("run-count").textContent = "已选 " + ids.length;
    $("period-scope").hidden = ids.length > 0 || Boolean(state.batchResults);
    $("attach-monitor-label").hidden = ids.length === 0;
    if (!ids.length) $("attach-monitor").checked = false;
    const splitAllowed = ids.length > 0 && !$("attach-monitor").checked;
    $("split-runs").disabled = !splitAllowed;
    if (!splitAllowed) $("split-runs").checked = false;
    $("split-sources").disabled = ids.length > 0;
    updatePeriodVisibility();
    if (!ids.length) {
      sheets();
      return;
    }
    const sources = new Set(state.observations.filter((record) => ids.includes(record.id)).map((record) => record.asset_id));
    $("assets").querySelectorAll("input").forEach((input) => (input.checked = sources.has(input.value)));
    updateSelection();
    if ($("combination").value !== "run") {
      $("combination").value = "run";
      combination();
    }
  }

  function renderResults(selected) {
    const names = new Map(state.assets.map((asset) => [asset.id, asset.payload.asset_name]));
    const results = new Map();
    for (const record of state.observations) {
      if (!record.id || !names.has(record.asset_id)) continue;
      if (state.batchResults && !state.batchResults.has(record.id)) continue;
      const result = results.get(record.id) || { id: record.id, observedAt: record.observed_at, names: new Set() };
      result.names.add(names.get(record.asset_id));
      if (String(record.observed_at) > String(result.observedAt)) result.observedAt = record.observed_at;
      results.set(record.id, result);
    }
    const rows = [...results.values()].sort((a, b) => String(b.observedAt).localeCompare(String(a.observedAt)));
    checks($("runs"), rows.map((result) => ({
      id: result.id,
      title: [[...result.names].join("、"), new Date(result.observedAt).toLocaleString(), result.id].join(" · "),
    })), selected);
    if (!$("runs").childElementCount) $("runs").append(node("p", "暂无可导出的巡检结果"));
    filterResults();
    updateResultSelection();
  }

  async function selectBatchResults(batchId) {
    state.batchResults = new Set();
    $("batch-scope").hidden = false;
    $("batch-clear").hidden = false;
    $("batch-scope").textContent = "正在加载批次结果";
    renderResults([]);
    const response = await fetch("/api/operations/batches/" + encodeURIComponent(batchId) + "/results");
    const result = await response.json();
    if (!response.ok || !result.ok) {
      $("batch-scope").textContent = result.error || "无法读取本批次结果";
      return;
    }
    const allowed = new Set(state.observations.map((item) => item.id));
    const ids = result.result_ids.filter((id) => allowed.has(id));
    state.batchResults = new Set(ids);
    $("batch-scope").textContent = result.name + " · 可导出 " + ids.length + " 条结果"
      + (ids.length > 30 ? "，请分次选择，每次最多 30 条" : "")
      + (result.unavailable ? " · 部分结果已不可访问" : "");
    renderResults(ids.length <= 30 ? ids : []);
  }

  $("batch-clear").onclick = () => {
    state.batchResults = null;
    $("batch-scope").hidden = true;
    $("batch-clear").hidden = true;
    const url = new URL(location.href);
    url.searchParams.delete("batch_id");
    history.replaceState(history.state, "", url);
    renderResults([]);
  };
  $("run-filter").oninput = filterResults;
  $("runs").onchange = updateResultSelection;
  $("run-clear").onclick = () => renderResults([]);

  let initialization;
  function active() {
    return root.closest(".page")?.classList.contains("active") ?? true;
  }
  window.initReportCenterPage = async (context = {}) => {
    try {
      initialization ||= init();
      await initialization;
      if (context.source_ids || context.run_id) tab("generate");
      if (context.source_ids || context.run_id) {
        $("asset-filter").value = "";
        $("asset-filter").oninput();
      }
      if (context.source_ids) {
        $("assets")
          .querySelectorAll("input")
          .forEach(
            (input) =>
              (input.checked = context.source_ids.includes(input.value)),
          );
        updateSelection();
      }
      if (context.run_id) {
        if (state.batchResults) $("batch-clear").onclick();
        const data = await api("observations");
        state.observations = data.observations;
        $("run-filter").value = "";
        renderResults([context.run_id]);
        if (!checked($("runs")).includes(context.run_id)) {
          message("此巡检结果不在当前可导出范围", true);
        }
      }
      await refresh();
    } catch (error) {
      initialization = null;
      message(error.message, true);
    }
  };
  window.addEventListener("workspace-page-change", (event) => {
    if (event.detail.page !== "report-center") clearTimeout(state.timer);
  });
  window.addEventListener("workspace-datasources-updated", () => {
    initialization = null;
  });
})();
