<script>
/* PyMentor bridge: передаёт результат тренажёра в портал (профиль ученика). */
(function () {
  var ATTEMPT = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  var T0 = Date.now(), args = {}, last = null, baseline = null, apiUsed = false, timer = null;
  function send(type, data) {
    var msg = {isStreamlitMessage: true, type: type};
    for (var k in data) msg[k] = data[k];
    window.parent.postMessage(msg, "*");
  }
  function fitHeight() {
    var h = Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0);
    send("streamlit:setFrameHeight", {height: Math.max(h, args.min_height || 600) + 10});
  }
  function badge(text) {
    var b = document.getElementById("pm-badge");
    if (!b) {
      b = document.createElement("div"); b.id = "pm-badge";
      b.style.cssText = "position:fixed;right:8px;bottom:8px;z-index:2147483647;background:#1f7a3a;color:#fff;" +
        "font:12px sans-serif;padding:4px 8px;border-radius:6px;opacity:.85;pointer-events:none";
      document.body.appendChild(b);
    }
    b.textContent = text;
  }
  function report(correct, total, details, source) {
    correct = Number(correct); total = Number(total);
    if (!(total > 0) || !(correct >= 0) || correct > total) return false;
    var key = correct + "/" + total + "|" + (details || "");
    if (key === last) return true;
    last = key;
    send("streamlit:setComponentValue", {dataType: "json", value: {
      attempt: ATTEMPT, correct: correct, total: total, percent: Math.round(100 * correct / total),
      details: String(details || "").slice(0, 500), source: source,
      seconds: Math.round((Date.now() - T0) / 1000), ts: Date.now()}});
    badge("💾 Нәтиже сақталды: " + correct + "/" + total);
    return true;
  }
  /* 1) Точный способ: вызвать из тренажёра PyMentor.saveResult(дұрыс, барлығы, "түсініктеме") */
  window.PyMentor = {saveResult: function (c, t, d) { apiUsed = true; return report(c, t, d, "api"); }};
  /* 2) postMessage {type: "pymentor-result", correct, total, details} */
  window.addEventListener("message", function (e) {
    var d = e.data || {};
    if (d.type === "streamlit:render") { args = d.args || {}; fitHeight(); }
    if (d.type === "pymentor-result" || d.type === "trainer-result") {
      apiUsed = true; report(d.correct, d.total, d.details, "api");
    }
  });
  /* 3) Авто: ищем на странице строку с результатом («Дұрыс: 7/10», «Ұпай: 8 из 10», «Нәтиже 85%») */
  var KW = /(дұрыс|ұпай|нәтиже|балл|результат|правильн|верн|score|correct|жауап|баға|итог|қорытынды)/i;
  function detect() {
    var text = document.body ? document.body.innerText : "", lines = text.split(/\n+/), found = null;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (!KW.test(line)) continue;
      var re = /(\d+)\s*(?:\/|из|ішінен|of)\s*(\d+)/gi, m;
      while ((m = re.exec(line))) {
        var c = +m[1], t = +m[2];
        if (t > 0 && c <= t && t <= 1000) found = [c, t, line.trim().slice(0, 200)];
      }
      if (!found) {
        var p = line.match(/(\d{1,3}(?:[.,]\d+)?)\s*%/);
        if (p) { var v = parseFloat(p[1].replace(",", ".")); if (v <= 100) found = [Math.round(v), 100, line.trim().slice(0, 200)]; }
      }
    }
    return found;
  }
  function scan() {
    fitHeight();
    if (apiUsed) return;
    var f = detect(), key = f ? f[0] + "/" + f[1] : "none";
    if (baseline === null) { baseline = key; return; }      // то, что было при загрузке («0/10»), не сохраняем
    if (f && (key !== baseline || last !== null)) report(f[0], f[1], f[2], "auto");
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(scan, 700); }
  window.addEventListener("load", function () {
    send("streamlit:componentReady", {apiVersion: 1});
    scan();
    new MutationObserver(schedule).observe(document.body, {subtree: true, childList: true, characterData: true});
    document.addEventListener("click", schedule, true);
    window.addEventListener("resize", fitHeight);
  });
})();
</script>
