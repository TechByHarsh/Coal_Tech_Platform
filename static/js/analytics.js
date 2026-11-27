/* Render Chart.js charts from the Django-serialised chart metadata. */
document.addEventListener("DOMContentLoaded", function () {
  var element = document.getElementById("chart-data");
  if (!element || typeof Chart === "undefined") return;
  var charts;
  try { charts = JSON.parse(element.textContent); } catch (error) { return; }
  if (typeof charts === "string") {
    try { charts = JSON.parse(charts); } catch (error) { return; }
  }
  if (!Array.isArray(charts)) return;

  var palette = ["#173F35", "#B9C5BE", "#8E9E95", "#D5DDD8", "#6B756F", "#AEB9B3"];
  var gridColor = "#E8EBE9";
  var textColor = "#6B756F";

  charts.forEach(function (spec) {
    var canvas = document.getElementById("chart-" + spec.id);
    if (!canvas) return;
    var type = spec.type === "line" ? "line" : (spec.type === "doughnut" || spec.type === "pie") ? "doughnut" : "bar";
    var datasets = (spec.datasets || []).map(function (ds, index) {
      return {
        label: ds.label || "Series " + (index + 1),
        data: ds.data || [],
        backgroundColor: type === "doughnut" ? (spec.labels || []).map(function (_, i) { return palette[i % palette.length]; }) : palette[index % palette.length],
        borderColor: type === "line" ? palette[index % palette.length] : undefined,
        borderWidth: type === "line" ? 2 : 0,
        tension: 0.3,
        fill: false,
        borderRadius: type === "bar" ? 4 : 0,
        maxBarThickness: 42
      };
    });
    new Chart(canvas.getContext("2d"), {
      type: type,
      data: { labels: spec.labels || [], datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 320, easing: "easeOutQuart" },
        plugins: {
          legend: { display: datasets.length > 1 || type === "doughnut", labels: { color: textColor, boxWidth: 12, font: { family: "Inter", size: 11 } } },
          tooltip: {
            callbacks: {
              label: function (context) {
                var parsed = context.parsed;
                var value = (parsed && typeof parsed === "object") ? parsed.y : parsed;
                return context.dataset.label + ": " + value;
              }
            }
          }
        },
        scales: type === "doughnut" ? {} : {
          x: {
            grid: { display: false },
            ticks: { color: textColor, maxRotation: 45, minRotation: 0, autoSkip: true, maxTicksLimit: 8, font: { size: 10 } }
          },
          y: { beginAtZero: true, grid: { color: gridColor }, ticks: { color: textColor, font: { size: 10 } } }
        }
      }
    });
  });
});
