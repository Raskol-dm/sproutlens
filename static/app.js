let D,
  tab = 0,
  sel = "Hygrometer",
  fid = "P2_07",
  tray = "P2_07",
  rid = "R17",
  network,
  route = null,
  filter = "",
  edgeFilter = "",
  whole = false,
  back = null;
const el = (id) => document.getElementById(id),
  v = (id) => el(id)?.value ?? "",
  esc = (x) =>
    String(x ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const captions = [
    "Семантическая сеть",
    "Фреймы",
    "Сценарии",
    "Правила и вывод",
  ],
  colors = {
    F: "#c7e9d7",
    I: "#cfe5fb",
    R: "#fbdfae",
    P: "#dcd3fa",
    N: "#ffcbc2",
    M: "#b8e3e3",
    G: "#e4e9a7",
  };
const btn = (t, js, cl = "") =>
    `<button type="button" class="${cl}" onclick="${esc(js)}">${esc(t)}</button>`,
  opts = (items, val) =>
    Object.entries(items)
      .map(
        ([k, n]) =>
          `<option value="${esc(k)}" ${k === val ? "selected" : ""}>${esc(n)}</option>`,
      )
      .join(""),
  select = (id, items, val = "", js = "", css = "") =>
    `<select aria-label="${id}" class="${css}" id="${id}" onchange="${esc(js)}">${opts(items, val)}</select>`,
  names = (o, pred = () => true) =>
    Object.fromEntries(
      Object.entries(o)
        .filter(([k, a]) => pred(a, k))
        .map(([k, a]) => [k, a.title || a.label || a]),
    ),
  inp = (id, title, val = "", args = "required") =>
    `<label>${esc(title)}<input id="${id}" value="${esc(val)}" ${args}></label>`,
  field = (t, x) => `<label>${esc(t)}${x}</label>`,
  table = (h, rows, active = -1) =>
    `<div class="scroll"><table><thead><tr>${h.map((a) => `<th>${esc(a)}</th>`).join("")}</tr></thead><tbody>${rows.map((r, i) => `<tr class="${i === active ? "picked" : ""}">${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`,
  box = (t, html) =>
    `<section class="card">${t ? `<h2>${t}</h2>` : ""}${html}</section>`,
  row = (x) => `<div class="row">${x}</div>`,
  det = (t, x, open = false) =>
    `<details ${open ? "open" : ""}><summary>${esc(t)}</summary>${x}</details>`,
  chip = (t) => `<span class="chip">${esc(t)}</span>`,
  note = (t, cl = "note") => `<div class="${cl}">${esc(t)}</div>`,
  jump = (i, frame = false) =>
    btn(
      (frame ? D.frames : D.nodes)[i]?.title || i,
      frame ? `showFrame('${i}')` : `showNode('${i}')`,
      "quiet",
    ),
  showNode = (i) => {
    sel = i;
    filter = edgeFilter = "";
    route = null;
    whole = false;
    switchTab(0);
  },
  showFrame = (i) => {
    fid = i;
    whole = false;
    switchTab(1);
  };
function switchTab(i) {
  tab = i;
  render();
  window.scrollTo(0, 0);
}
function alertError(msg) {
  if (el("dlg").open) {
    el("problem").innerHTML = note(msg, "fail");
    el("problem").scrollIntoView({ block: "nearest" });
  } else {
    el("error").hidden = false;
    el("error").textContent = msg;
    window.scrollTo(0, 0);
  }
}
async function call(data, done) {
  el("busy").hidden = false;
  try {
    let response = await fetch("/api", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...data, author: v("author") }),
      }),
      j = await response.json();
    if (!response.ok) throw Error(j.error);
    el("error").hidden = true;
    if (j.state) {
      D = j.state;
      back = null;
      route = null;
      el("dlg").close();
      if (done) done(j.state);
      render();
      window.scrollTo(0, 0);
    } else if (done) done(j.result);
  } catch (e) {
    alertError(e.message);
  } finally {
    el("busy").hidden = true;
  }
}
function panel() {
  let a = D.last,
    run = D.run,
    summary = `<h2>Что изменилось</h2>`;
  if (!a.op)
    return (
      summary +
      note("Граф загружен. Сеть и соответствия проверены.") +
      `<p>После записи здесь появятся добавленные и удалённые факты, работа демонов и новый маршрут.</p>` +
      checks()
    );
  const lines = (arr, c = "+") =>
    arr
      .map(
        (x) =>
          `<div class="tx ${c === "+" ? "plus" : "minus"}">${c} ${esc(x)}</div>`,
      )
      .join("");
  const titles = {
    semantic: "Сеть",
    frames: "Фреймы",
    runs: "Сценарии",
    rules: "Правила",
    materialized: "OWL и наследование",
  };
  const actions = {
    node: "Новое понятие",
    class: "Новый класс",
    instance: "Новый экземпляр",
    edit: "Изменение слота",
    delete: "Удаление",
    rule: "Запись правила",
    need: "Вычисление",
    start: "Запуск",
    step: "Шаг сценария",
    finish: "До конца",
    infer: "Прямой вывод",
    reset: "Сброс",
    edge: "Новая связь",
  };
  let result =
    summary +
    `<h3>${esc(actions[a.op])} · ${esc(a.id || run.id)}</h3><small>${esc(a.author)} · ${esc(a.time.slice(11, 19))} UTC</small>` +
    note("✓ Словарь и SHACL пройдены") +
    (a.conflicts.length
      ? note("Общий слот с " + a.conflicts.join(", "), "warn")
      : "") +
    `<h3>Пересчёт · ${a.cycles} срабатываний</h3>${a.events.map((e) => `<p>${esc(e)}</p>`).join("")}`;
  let routeText = (t) =>
    t[0]
      ? t[0] + " → " + (t[1] || "конец") + " · " + t[2]
      : "нет активного шага";
  result +=
    `<h3>Переход</h3><p>Было · ${esc(routeText(a.route0))}</p><p><b>Стало · ${esc(routeText(a.route1))}</b></p><h3>Заключения</h3>` +
    (lines(a.added) + lines(a.removed, "−") || "<p>Без изменений</p>");
  for (let [k, d] of Object.entries(a.changes)) {
    result += det(
      `${titles[k]}   +${d.added.length}   −${d.removed.length}`,
      lines(d.added) + lines(d.removed, "−") || "Без изменений",
      k === "materialized" && d.added.length > 0 && d.added.length < 12,
    );
  }
  return result + checks() + `<small>Сохранено в knowledge.trig</small>`;
}
function checks() {
  return det(
    "Проверка моделей · " + D.problems.length,
    D.problems.length
      ? D.problems.map((t) => note(t, "warn")).join("")
      : "Циклов, дубликатов, изолированных вершин и расхождений не найдено.",
  );
}
function render() {
  if (network) {
    network.destroy();
    network = null;
  }
  if (!D.nodes[sel]) sel = "Operator";
  if (!D.frames[fid]) fid = "Operator";
  if (!D.trays.includes(tray)) tray = D.trays[0];
  el("nav").innerHTML = captions
    .map((t, i) => btn(t, `switchTab(${i})`, i === tab ? "active" : ""))
    .join("");
  el("panel").innerHTML = panel();
  el("main").innerHTML =
    `<div class="eyebrow">База знаний &nbsp; / &nbsp; 0${tab + 1}</div><div class="spread"><h1>${captions[tab]}</h1>${[`${Object.keys(D.nodes).length} понятий · ${D.edges.length} связей`, `${Object.values(D.frames).filter((a) => a.kind === "instance").length} экземпляров`, "Обход лотка · 8 сцен", D.rules.length + " продукций"][tab]}</div>` +
    [semantic, frames, scenario, rules][tab]();
  if (tab <= 1) draw(tab === 1);
  if (tab === 3) {
    let pick = document.querySelector("tr.picked");
    if (pick)
      pick.closest(".scroll").scrollTop = Math.max(0, pick.offsetTop - 170);
  }
}
function graphBox(frame = false) {
  let groups = frame
    ? ""
    : select(
        "group",
        { "": "Все группы", ...D.groups },
        filter,
        "filter=this.value;whole=true;route=null;render()",
      ) +
      select(
        "relation",
        { "": "Все связи", ...names(D.rel) },
        edgeFilter,
        "edgeFilter=this.value;whole=true;route=null;render()",
      );
  return (
    row(
      groups +
        btn(whole ? "Соседи" : "Весь граф", "whole=!whole;render()") +
        btn("Вписать", "network.fit()"),
    ) +
    '<div id="graph"></div><div class="legend">' +
    Object.entries(D.groups)
      .map(
        ([k, t]) =>
          `<span><i class="dot" style="background:${colors[k]}"></i>${esc(t)}</span>`,
      )
      .join("") +
    "</div><small>Колесо меняет масштаб. Нажмите на вершину для перехода.</small>"
  );
}
function draw(frame) {
  let all = frame ? D.frames : D.nodes,
    id = frame ? fid : sel,
    edges = frame ? D.links : D.edges,
    valid = new Set(
      Object.keys(all).filter(
        (k) => frame || !filter || all[k].group === filter,
      ),
    );
  edges = edges.filter(
    ([a, p, b]) =>
      valid.has(a) &&
      valid.has(b) &&
      (frame || !edgeFilter || p === edgeFilter),
  );
  let ids = [...valid],
    path = !frame && route ? route.path : [],
    order = !frame && route ? route.order : [];
  if (!whole || (!frame && edgeFilter)) {
    edges = edges.filter(
      ([a, p, b]) =>
        whole ||
        (order.length
          ? order.includes(a) && order.includes(b)
          : a === id || b === id),
    );
    ids = [
      ...new Set(
        edges.flatMap((e) => [e[0], e[2]]).concat(order, whole ? [] : [id]),
      ),
    ];
  }
  let count = ids.length,
    compact = count > 10;
  let nodes = ids.map((k, j) => {
    let a = all[k],
      g = frame ? D.nodes[a.concept]?.group : a.group,
      idx = order.indexOf(k),
      recent = D.last.id === k;
    let center = k === id && !whole && !order.length,
      angle = (2 * Math.PI * j) / Math.max(1, count),
      radius = count < 7 ? 180 : 260;
    return {
      id: k,
      x: center ? 0 : Math.round(Math.cos(angle) * radius * 1.35),
      y: center ? 0 : Math.round(Math.sin(angle) * radius * 0.76),
      label:
        (idx >= 0 ? idx + 1 + " · " : "") + a.title.replace(/ (?!.* )/, "\n"),
      shape: "box",
      margin: 10,
      borderWidth: k === id || recent ? 3 : 1,
      color: {
        background: recent ? "#ffe39e" : colors[g] || "#e4eee6",
        border: k === id ? "#154f3b" : recent ? "#ad6500" : "#96afa3",
      },
      font: { size: 16, color: "#173a2b" },
    };
  });
  let arcs = edges.map(([a, p, b]) => {
    let used = path.some(
        (x, i) =>
          i > 0 &&
          ((path[i - 1] === a && x === b) || (path[i - 1] === b && x === a)),
      ),
      t = frame ? p : D.rel[p].title;
    return {
      from: a,
      to: b,
      label: compact && !used ? "" : t,
      title: esc(t),
      arrows: "to",
      width: used ? 4 : 1.3,
      color: used ? "#c87616" : "#89a398",
      font: { size: 13, background: "white", align: "middle" },
      smooth: { type: "curvedCW", roundness: 0.09 },
    };
  });
  network = new vis.Network(
    el("graph"),
    { nodes, edges: arcs },
    {
      layout: { randomSeed: 16, improvedLayout: compact },
      physics: compact
        ? {
            solver: "barnesHut",
            stabilization: { iterations: 210 },
            barnesHut: { gravitationalConstant: -8000, springLength: 165 },
          }
        : false,
      interaction: { hover: true },
      edges: { arrowStrikethrough: false },
    },
  );
  network.on("click", (p) => {
    if (p.nodes.length) (frame ? showFrame : showNode)(p.nodes[0]);
  });
}
const queries = {
  semantic:
    "SELECT ?role ?process WHERE {\n  ?role b:does ?process . ?process b:makes b:Log .\n} ORDER BY ?role ?process",
  frames:
    "SELECT ?sensor ?tray ?v WHERE {\n  ?sensor a ex:Sensor . ?sensor ex:mounted ?tray .\n  ?sensor ex:reading ?v .\n} ORDER BY ?sensor",
  dataset:
    "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g",
};
function queryBox(g) {
  return box(
    "Запрос по образцу",
    row(
      select(
        "qg",
        {
          semantic: "Сеть · b:",
          frames: "Фреймы · ex:",
          dataset: "Именованные графы",
        },
        g,
        "el('query').value=queries[this.value]",
      ) +
        btn(
          "Выполнить SELECT",
          "call({op:'query',graph:v('qg'),query:v('query')},a=>el('result').innerHTML=table(a[0],a.slice(1).map(r=>r.map(esc))))",
          "primary",
        ),
    ) +
      `<textarea id="query" class="space">${esc(queries[g])}</textarea><div id="result"></div>`,
  );
}
function semantic() {
  let a = D.nodes[sel];
  return (
    `<div class="split">${box("", row(btn("+ Понятие", "createNode()", "primary") + btn("+ Связь", "createEdge()") + btn("Проверить сеть", "call({op:'audit'},a=>el('audit').innerHTML=note(a.join(' • ')||'Ошибок нет'))")) + '<div id="audit"></div>' + graphBox())}
 ${box(
   "",
   select("node", names(D.nodes), sel, "showNode(this.value)", "wide") +
     `<div class="space">${chip(D.groups[a.group])} <code>${sel}</code></div><p class="space">${esc(a.definition)}</p>` +
     row(
       a.frames
         .map((k) =>
           btn("Фрейм → " + D.frames[k].title, `showFrame('${k}')`, "primary"),
         )
         .join("") +
         ("IFRM".includes(a.group) && !a.frames.length
           ? btn("Создать фрейм", "fromConcept()", "primary")
           : "") +
         (a.group === "N" ? btn("К правилам", "switchTab(3)") : "") +
         (a.group === "P" ? btn("К сценарию", "switchTab(2)") : ""),
     ) +
     `<h3 class="space">Связи и наследование</h3>` +
     table(
       ["Свойство", "Объект", "Источник"],
       a.card.map(([p, b, o]) => [
         esc(p),
         jump(b),
         o === sel ? "своё" : jump(o),
       ]),
     ),
 )}</div>` +
    box(
      "Поиск пути",
      row(
        select("start", names(D.nodes), sel) +
          " → " +
          select("end", names(D.nodes), route?.end || "Log") +
          btn("В ширину · BFS", "findPath('BFS')") +
          btn("В глубину · DFS", "findPath('DFS')"),
      ) +
        (route
          ? note(
              route.mode +
                " · посещено " +
                route.count +
                " · путь " +
                (route.path.join(" → ") || "не найден"),
            ) + det("Порядок обхода", route.order.join(" → "), true)
          : ""),
    ) +
    queryBox("semantic") +
    box(
      "Словарь отношений",
      table(
        ["Связь", "Обратное имя", "Из", "В", "Транз."],
        Object.values(D.rel).map((a) => [
          a.title,
          a.inverse,
          a.domain,
          a.range,
          a.transitive ? "да" : "нет",
        ]),
      ),
    )
  );
}
function findPath(mode) {
  let i = v("start"),
    end = v("end");
  call({ op: "search", mode, id: i, end }, (a) => {
    route = { ...a, end, mode };
    sel = i;
    whole = false;
    filter = edgeFilter = "";
    render();
  });
}
let cls = () => names(D.frames, (a) => ["class", "role"].includes(a.kind));
const cellKeys = ["q1", "q2", "q3", "q4"];
const positions = [
  "верхний левый",
  "верхний правый",
  "нижний левый",
  "нижний правый",
];
const pct = (x) =>
  (Number(x) * 100).toLocaleString("ru-RU", { maximumFractionDigits: 3 }) +
  " %";
function maps(ids) {
  return (
    '<div class="maps">' +
    ids
      .map((id) => {
        const f = D.frames[id],
          g = D.grids[id];
        const action = D.trace.find(
          (t) => t.subject === id && t.slot === "action",
        );
        const issue = D.trace.find(
          (t) => t.subject === id && t.slot === "issue",
        );
        const header =
          "<strong>" +
          esc(f.title) +
          "</strong> · день " +
          esc(f.slots.day.value) +
          " · " +
          pct(f.slots.green.value);
        let visual = "",
          reason = "";
        if (g) {
          const score = Number(g.score).toFixed(4).replace(".", ",");
          visual =
            '<div class="mini">' +
            g.values
              .map(
                (x) =>
                  '<span style="background:hsl(146 34% ' +
                  (97 - Number(x) * 26) +
                  '%)">' +
                  pct(x) +
                  "</span>",
              )
              .join("") +
            "</div>";
          reason =
            '<div>U = <b title="' +
            esc(g.score) +
            '">' +
            score +
            "</b> · " +
            jump(g.id, true) +
            "</div>";
          if (issue?.value === "uneven") {
            const min = Math.min(...g.values);
            const weak = positions.filter(
              (x, i) => Number(g.values[i]) === min,
            );
            reason +=
              '<b class="inspect">Осмотреть участок с минимумом · ' +
              weak.join(", ") +
              " (" +
              pct(min) +
              ")</b>";
          }
        } else {
          reason = "<small>Карты нет. Равномерность не оценена.</small>";
        }
        return (
          '<div class="map">' +
          visual +
          "<div>" +
          header +
          reason +
          "<div>" +
          esc(action?.value || "—") +
          " · " +
          esc(action?.rule || "—") +
          (issue ? " · " + esc(issue.rule) + " / " + esc(issue.value) : "") +
          "</div></div></div>"
        );
      })
      .join("") +
    "</div>"
  );
}
function editGrid(i) {
  const slots = D.frames[i].slots;
  modal(
    "Карта покрытия · " + i,
    '<div class="two">' +
      cellKeys.map((k) => inputSlot(k, slots[k], slots[k].value)).join("") +
      "</div>" +
      note(
        "Введите четыре доли от 0 до 1. Их среднее должно совпадать с покрытием лотка.",
      ),
    () => call({ op: "edit", id: i, fields: values(false) }),
  );
}
function frames() {
  let a = D.frames[fid],
    par = a.kind === "instance" ? a.parent : fid;
  function tree(p = "", level = 0) {
    return Object.entries(cls())
      .filter(([k]) => D.frames[k].parent === p)
      .map(
        ([k, t]) =>
          `<div style="padding-left:${12 * level}px">${btn((level ? "↳ " : "") + t, `showFrame('${k}')`, k === par ? "active" : "")}</div>` +
          tree(k, level + 1),
      )
      .join("");
  }
  let list = Object.entries(D.frames)
    .filter(([k, t]) => t.kind === "instance" && t.chain.includes(par))
    .map(([k, t]) => jump(k, true))
    .join(" ");
  let info = `<div class="spread"><h2>${esc(a.title)}</h2>${chip(fid)}</div><p>${a.chain.map((x) => esc(D.frames[x]?.title)).join(" ← ") || esc(a.kind)} · ${esc(a.author)} · ${esc(a.created)}</p>`;
  let slots = Object.entries(a.slots).map(([k, b]) => [
    `<b>${esc(b.label)}</b>${b.required ? " *" : ""}<br><small>${k}</small>`,
    esc(b.value || "—"),
    b.type + " · " + b.mode + (b.lo ? " <br>" + b.lo + "…" + b.hi : ""),
    b.source === fid ? "своё" : b.source ? jump(b.source, true) : "—",
    b.needed ? "IF-NEEDED" : "IF-ADDED",
    b.needed
      ? a.kind === "instance"
        ? btn("Вычислить", `call({op:'need',id:fid,slot:'${k}'})`)
        : ""
      : a.kind === "instance" || (b.mode !== "U" && b.mode !== "S")
        ? cellKeys.includes(k)
          ? btn("Изменить", "editGrid(fid)")
          : btn("Изменить", `editSlot('${k}')`)
        : "",
  ]);
  return (
    box(
      "",
      row(
        select("fid", names(D.frames), fid, "showFrame(this.value)") +
          btn("+ Класс", "newClass()") +
          btn("+ Экземпляр", "newInstance()", "primary") +
          btn("В сеть →", `showNode('${a.concept}')`) +
          (["instance", "class", "role"].includes(a.kind)
            ? btn("Удалить", "removeFrame()", "danger")
            : ""),
      ),
    ) +
    box(
      "",
      info +
        (D.actions[fid] ? note(D.actions[fid]) : "") +
        (D.grids[fid] ? maps([fid]) : "") +
        (a.kind === "instance" && a.chain.includes("CoverageGrid")
          ? maps([a.slots.observed.value]) +
            btn("Изменить карту", "editGrid(fid)")
          : "") +
        (slots.length
          ? table(
              ["Слот", "Значение", "Тип / насл.", "Откуда", "Демон", ""],
              slots,
            )
          : "") +
        det(
          "Системные слоты и исходные факты",
          table(
            ["Свойство", "Значение"],
            a.data.map((r) => r.map(esc)),
          ),
          !slots.length,
        ),
    ) +
    `<div class="split">${box("Сеть фреймов", graphBox(true))}${box("Иерархия AKO", '<div class="tree">' + tree() + '</div><h3 class="space">Экземпляры класса</h3>' + row(list || "Нет экземпляров"))}</div>` +
    queryBox("frames")
  );
}
function scenario() {
  let r = D.run,
    c = D.scenes[r.current],
    focus = r.tray || tray,
    passed = r.log.map((t) => t.scene),
    pos = {
      S1: [100, 56],
      S2: [325, 56],
      S3: [550, 56],
      S4: [800, 56],
      Manual: [800, 165],
      Fault: [325, 165],
      S5: [550, 282],
      S6: [800, 282],
    };
  let svg = `<svg id="sceneMap" viewBox="0 0 910 340"><defs><marker id="arr" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#627f70"/></marker></defs>`;
  for (let [k, s] of Object.entries(D.scenes)) {
    let [x, y] = pos[k];
    for (let dest of new Set(
      [s.default, ...s.moves.map((x) => x[1])].filter(Boolean),
    )) {
      let [xx, yy] = pos[dest],
        live = k === r.current && r.next === dest,
        used = r.log.some((l) => l.scene === k && l.next === dest),
        vert = yy !== y;
      let d = vert
        ? `M${x} ${y + 29} L${x} ${yy - 52} L${xx} ${yy - 52} L${xx} ${yy - 30}`
        : `M${x + 91} ${y} L${xx - 92} ${y}`;
      if (k === "S4") d = "M889 56 H904 V222 H550 V252";
      if (k === "Manual") d = "M800 194 V229 H550 V252";
      if (k === "S3" && dest === "Fault") d = "M490 85 L415 135";
      if (k === "S3" && dest === "Manual") d = "M550 85 V165 H708";
      svg += `<path d="${d}" fill="none" stroke="${live ? "#c87616" : used ? "#154f3b" : "#95aa9d"}" stroke-width="${live || used ? 4 : 2}" stroke-dasharray="${used || live ? "0" : "6 5"}" marker-end="url(#arr)"/>`;
    }
  }
  for (let [k, s] of Object.entries(D.scenes)) {
    let [x, y] = pos[k],
      active = k === r.current,
      done = passed.includes(k);
    svg += `<rect x="${x - 90}" y="${y - 28}" width="180" height="56" rx="11" fill="${active ? "#154f3b" : done ? "#d8efe0" : r.next === k ? "#ffedc7" : "#f3f6f2"}" stroke="${r.next === k ? "#c87616" : "#94ad9c"}" stroke-width="1.5"/><text x="${x}" y="${y - 5}" fill="${active ? "white" : "#254a35"}" text-anchor="middle" font-size="12">${done ? "✓ " : ""}${k}</text><text x="${x}" y="${y + 14}" fill="${active ? "white" : "#172f26"}" text-anchor="middle" font-size="14" font-weight="bold">${esc(s.title)}</text>`;
  }
  return (
    box(
      "",
      row(
        select("scenario", { Round: "Обход лотка" }) +
          select(
            "tray",
            names(D.frames, (a, k) => D.trays.includes(k)),
            focus,
            "tray=this.value",
          ) +
          btn("Запустить", "call({op:'start',id:v('tray')})", "primary") +
          (c
            ? btn("Шаг", "step('step')") + btn("До конца", "step('finish')")
            : "") +
          btn("Сбросить", "call({op:'reset'})"),
      ) +
        (r.id
          ? note(
              r.id +
                " · " +
                focus +
                " · " +
                (c
                  ? r.current + " → " + (r.next || "конец") + " · " + r.rule
                  : "Завершён") +
                " • " +
                D.actions[focus],
            )
          : "") +
        svg +
        "</svg>" +
        (c
          ? `<h3>${esc(c.title)}</h3><p>Предусловие · ${esc(c.pre)}. Действие · ${esc(c.action)}. Слот результата · ${esc(c.out)}.</p>` +
            (c.out === "answer" ? inp("answer", "Комментарий для журнала") : "")
          : "") +
        row(
          btn("Открыть лоток", `showFrame('${focus}')`) +
            btn("Объяснить вывод", `tray='${focus}';switchTab(3)`),
        ),
    ) +
    box(
      "Журнал шагов",
      table(
        ["№", "Сцена", "Слот", "Демон", "Переход", "Далее"],
        r.log.map((l) => [
          l.step,
          esc(l.title),
          esc(l.slot + " = " + l.value),
          esc(l.demons.join(", ") || "—"),
          esc(l.rule),
          l.next || "конец",
        ]),
      ) +
        det(
          "Слоты прогона",
          table(
            ["Слот", "Значение"],
            Object.entries(r.slots).map((r) => r.map(esc)),
          ),
          true,
        ),
    ) +
    box(
      "Все сцены",
      table(
        ["ID", "Предусловие", "Действие", "Результат", "Переходы"],
        Object.entries(D.scenes).map(([k, s]) => [
          k,
          s.pre,
          s.action,
          s.out,
          s.moves.map((x) => x.join(" → ")).join(", ") +
            " " +
            (s.default || "конец"),
        ]),
      ),
    )
  );
}
function step(op) {
  call({ op, answer: v("answer") });
}
function rules() {
  let rules = [...D.rules].sort((a, b) => a.id.localeCompare(b.id)),
    r = rules.find((x) => x.id === rid) || rules[0],
    trace = D.trace.filter((t) => t.subject === tray),
    a = trace.find((t) => t.slot === "action");
  let goals = Object.fromEntries(
    rules.map((t) => [t.slot + "=" + t.value, t.slot + " = " + t.value]),
  );
  return (
    box(
      "",
      row(
        select(
          "which",
          names(D.frames, (a, k) => D.trays.includes(k)),
          tray,
          "tray=this.value;back=null;render()",
        ) +
          btn("Прямой вывод", "call({op:'infer'})", "primary") +
          btn("+ Правило", "ruleForm()") +
          '<a class="btn" href="/export" download>Выгрузить трассу</a>',
      ) +
        maps(
          D.trays.filter(
            (x) => x === tray || D.grids[x] || ["P2_07", "P2_08"].includes(x),
          ),
        ) +
        note(
          (D.actions[tray] || "Вывод отсутствует") +
            (a
              ? " · " +
                a.rule +
                " · приоритет " +
                a.priority +
                (a.rejected.length
                  ? " · отклонены " + a.rejected.join(", ")
                  : "")
              : ""),
        ) +
        row(
          select("goal", goals, back?.goal || "action=review") +
            btn("Проверить гипотезу", "hypothesis()") +
            btn(
              "Как получено?",
              `el('proof').open=true;el('proof').scrollIntoView()`,
            ),
        ) +
        (back
          ? note(
              (back.proved ? "Подтверждено" : "Не доказано") +
                " · " +
                back.goal +
                " · фактически " +
                (back.actual || "нет значения"),
            ) +
            back.questions
              .map(
                (q) =>
                  note(
                    "Нужно значение " + q.slot + ". Зачем? " + q.why,
                    "warn",
                  ) +
                  (D.frames[tray].slots[q.slot]
                    ? btn("Ответить", `editSlot('${q.slot}',tray,true)`)
                    : q.slot === "uniformity"
                      ? "Добавьте карту покрытия для этого лотка"
                      : "Проверьте связанный датчик"),
              )
              .join("") +
            det(
              "Трасса обратного вывода",
              "<pre>" + esc(back.steps.join("\n")) + "</pre>",
            )
          : "") +
        `<details id="proof" class="space"><summary>Как получено · ${trace.length} срабатываний</summary>${table(
          ["Цикл", "Правило", "Факты", "Заключение", "Отклонены"],
          trace.map((t) => [
            t.cycle,
            btn(t.rule, `rid='${t.rule}';render()`),
            esc(
              Object.entries(t.facts)
                .map((x) => x.join("="))
                .join(" · "),
            ),
            t.slot + " = " + t.value,
            t.rejected.join(", "),
          ]),
        )}</details>`,
    ) +
    `<div class="split">${box(
      "База продукций",
      table(
        ["i", "Название", "Q", "P", "Приор."],
        rules.map((t) => [
          btn(t.id, `rid='${t.id}';render()`),
          esc(t.label),
          t.scope,
          esc(t.precondition),
          t.priority,
        ]),
        rules.indexOf(r),
      ),
    )}
 ${box(esc(r.id + " · " + r.label), `<p>Q · ${r.scope}<br>P · ${esc(r.precondition)}<br>N · ${r.postAction}</p>` + jump(r.source) + "<pre>" + esc(r.core) + "</pre>" + btn("Изменить правило", `ruleForm('${r.id}')`, "primary") + note("Общий слот " + r.slot + " · " + (r.conflicts.join(", ") || "нет конкурентов"), "warn"))}</div>`
  );
}
function hypothesis(goal = v("goal")) {
  let [slot, value] = goal.split("=");
  call({ op: "backward", id: tray, slot, value }, (a) => {
    back = { ...a, goal };
    render();
  });
}
function modal(title, body, save, submit = "Сохранить") {
  el("form").innerHTML =
    `<form id="modalForm"><div class="spread"><h2>${title}</h2>${btn("Закрыть", "el('dlg').close()")}</div>${body}<div id="problem"></div><button class="primary" type="submit">${submit}</button></form>`;
  el("modalForm").onsubmit = (e) => {
    e.preventDefault();
    save();
  };
  el("dlg").showModal();
}
const idFields = () =>
  '<div class="two">' +
  inp("id", "ID · латиница") +
  inp("label", "Название") +
  "</div>";
function createNode() {
  modal(
    "Добавление понятия",
    idFields() +
      inp("definition", "Определение") +
      field("Группа", select("grp", D.groups, "F")) +
      field("Связь", select("rel", names(D.rel), "ako")) +
      field("Целевое понятие", select("target", names(D.nodes), sel)) +
      `<label class="check"><input type="checkbox" id="create" checked>Сразу создать фрейм для объекта, роли или модуля</label>`,
    () => {
      let id = v("id");
      call(
        {
          op: "node",
          id,
          label: v("label"),
          group: v("grp"),
          definition: v("definition"),
          rel: v("rel"),
          target: v("target"),
          create: el("create").checked && "FIRM".includes(v("grp")),
        },
        () => {
          sel = id;
          whole = false;
          filter = edgeFilter = "";
        },
      );
    },
  );
}
function fromConcept() {
  call({ op: "class", id: sel, parent: "" }, () => {
    tab = 1;
    fid = sel;
  });
}
function createEdge() {
  modal(
    "Связь от «" + esc(D.nodes[sel].title) + "»",
    field("Тип", select("rel", names(D.rel), "makes")) +
      field("Цель", select("target", names(D.nodes), "Reading")),
    () => call({ op: "edge", id: sel, rel: v("rel"), target: v("target") }),
  );
}
function newClass() {
  modal(
    "Новый класс или вставка в AKO",
    idFields() +
      inp("definition", "Определение") +
      field(
        "Родитель",
        select(
          "parent",
          cls(),
          cls()[fid] ? fid : D.frames[fid].parent || "Sensor",
          "classExtra()",
        ),
      ) +
      '<div id="extra"></div>',
    () => {
      let id = v("id");
      call(
        {
          op: "class",
          id,
          label: v("label"),
          parent: v("parent"),
          definition: v("definition"),
          child: v("child"),
          fields: values(true),
        },
        () => (fid = id),
      );
    },
  );
  classExtra();
}
function classExtra() {
  let p = v("parent");
  el("extra").innerHTML =
    field(
      "Переподчинить прямого потомка",
      select("child", {
        "": "Без вставки",
        ...names(D.frames, (a, k) => a.parent === p && !!cls()[k]),
      }),
    ) +
    '<div class="space two">' +
    Object.entries(D.frames[p].slots)
      .filter(([k, a]) => ["O", "R"].includes(a.mode))
      .map(([k, a]) => inputSlot(k, a, ""))
      .join("") +
    "</div>";
}
function inputSlot(k, a, value = "", newForm = false) {
  let required =
      a.required && newForm && (!a.value || a.mode === "U") ? "required" : "",
    id = "slot_" + k,
    t =
      a.label +
      (a.required ? " *" : "") +
      (a.lo ? " [" + a.lo + "…" + a.hi + "]" : "") +
      (a.value && value === "" ? " · по умолчанию " + a.value : "");
  if (a.mode === "S") return note(a.label + " · " + a.value + " (S)");
  if (a.type === "boolean" || cls()[a.type]) {
    let items =
      a.type === "boolean"
        ? { true: "Да", false: "Нет" }
        : names(
            D.frames,
            (b) => b.kind === "instance" && b.chain.includes(a.type),
          );
    return field(
      t,
      select(id, { "": "Выберите значение", ...items }, value).replace(
        "<select",
        "<select " + required,
      ),
    );
  }
  return inp(id, t, value, required);
}
function values(skip) {
  return Object.fromEntries(
    [...document.querySelectorAll('#modalForm [id^="slot_"]')]
      .filter((e) => !skip || e.value)
      .map((e) => [e.id.slice(5), e.value]),
  );
}
function newInstance() {
  modal(
    "Создание экземпляра",
    idFields() +
      field(
        "Прототип",
        select(
          "parent",
          cls(),
          cls()[fid] ? fid : D.frames[fid].parent || "Hygrometer",
          "instanceExtra()",
        ),
      ) +
      '<div id="extra" class="two"></div><small>* Обязательные поля. Пустое поле с указанным значением по умолчанию наследуется.</small>',
    () => {
      let id = v("id");
      call(
        {
          op: "instance",
          id,
          label: v("label"),
          parent: v("parent"),
          fields: values(true),
        },
        () => (fid = id),
      );
    },
  );
  instanceExtra();
}
function instanceExtra() {
  el("extra").innerHTML = Object.entries(D.frames[v("parent")].slots)
    .filter(([k, a]) => !a.needed)
    .map(([k, a]) => inputSlot(k, a, "", true))
    .join("");
}
function editSlot(k, i = fid, recheck = false) {
  let a = D.frames[i].slots[k],
    goal = back?.goal;
  modal(
    "Изменение слота · " + i,
    inputSlot(k, a, a.value) +
      note(
        "Пустое значение снимает собственное присвоение. SHACL проверит обязательность.",
      ),
    () =>
      call({ op: "edit", id: i, fields: values(false) }, () => {
        if (recheck) hypothesis(goal);
      }),
  );
}
function removeFrame() {
  call({ op: "refs", id: fid }, (a) =>
    modal(
      "Удаление · " + fid,
      note(
        "IF-REMOVED · зависимостей " +
          a.length +
          ". При каскаде удалятся также обязательные зависимые объекты. Закройте окно для отмены.",
        "warn",
      ) +
        "<pre>" +
        esc(a.join("\n")) +
        "</pre>",
      () =>
        call(
          { op: "delete", id: fid, cascade: true },
          () => (fid = D.frames[fid]?.parent || "Hygrometer"),
        ),
      "Удалить каскадно",
    ),
  );
}
function ruleForm(id) {
  let a = D.rules.find((x) => x.id === id) || {
    ...D.template,
    id: D.rules.some((x) => x.id === D.template.id) ? "" : D.template.id,
  };
  let submit = () => {
    let data = Object.fromEntries(
      [
        "id",
        "label",
        "scope",
        "source",
        "precondition",
        "postAction",
        "priority",
        "core",
      ].map((k) => [k, v(k)]),
    );
    call({ op: "preview", id: data.id, core: data.core }, (conf) => {
      if (conf.length && !el("ack").checked) {
        el("problem").innerHTML = note(
          "Правила " +
            conf.join(", ") +
            " пишут в тот же слот. Уточните приоритет и подтвердите выбор.",
          "warn",
        );
        return;
      }
      call({ op: "rule", ...data }, () => (rid = data.id));
    });
  };
  modal(
    id ? "Редактирование продукции" : "Новая продукция",
    `<div class="two">${inp("id", "i · код", a.id, id ? "readonly" : "required")}${inp("label", "Название", a.label)}${field("Q · класс", select("scope", cls(), a.scope))}${inp("precondition", "P · условие", a.precondition)}${inp("postAction", "N · процедура", a.postAction, "readonly")}${inp("priority", "Приоритет", a.priority, 'required type="number"')} </div>` +
      field(
        "Источник",
        select(
          "source",
          names(D.nodes, (b) => b.group === "N"),
          a.source,
        ),
      ) +
      field(
        "Ядро A → B · SPARQL Update",
        `<textarea id="core" required>${esc(a.core)}</textarea>`,
      ) +
      `<label class="check"><input type="checkbox" id="ack">Подтверждаю приоритет при общем слоте</label>`,
    submit,
  );
}
el("error").onclick = () => (el("error").hidden = true);
fetch("/state")
  .then((r) => r.json())
  .then((data) => {
    D = data;
    render();
  })
  .catch((e) => alertError(e.message));
