// 本地运行垫片（原站没有这个文件）。
// ① 把所有 alert 换成静默记录，避免阻塞 JS 线程、卡死工作流；
// ② 收集未捕获异常，方便定位。
// js/ 里所有 alert( 已被批量替换成 __quietAlert(，定义在这里。
(function () {
  window.__alerts = window.__alerts || [];
  window.__errors = window.__errors || [];

  // alert 的静默替代：只入队 + 控制台，永不弹窗
  window.__quietAlert = function (msg) {
    try {
      window.__alerts.push(String(msg));
      console.warn("[alert suppressed]", msg);
    } catch (_) {}
  };

  // 兜底：万一还有漏网的 alert
  window.alert = window.__quietAlert;

  window.addEventListener("error", function (e) {
    window.__errors.push({
      msg: e.message,
      src: (e.filename || "").split("/").slice(-2).join("/"),
      line: e.lineno,
      col: e.colno,
      stack: (e.error && e.error.stack) ? String(e.error.stack).split("\n").slice(0, 6) : null,
    });
    console.warn("[js error]", e.message, e.filename + ":" + e.lineno);
  });

  window.addEventListener("unhandledrejection", function (e) {
    window.__errors.push({
      msg: "unhandled: " + ((e.reason && e.reason.message) || e.reason),
    });
  });
})();
