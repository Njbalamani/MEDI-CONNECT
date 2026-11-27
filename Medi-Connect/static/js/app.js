(function () {
  function getCookie(name) {
    var parts = document.cookie ? document.cookie.split(";") : [];
    for (var index = 0; index < parts.length; index += 1) {
      var part = parts[index].trim();
      if (part.indexOf(name + "=") === 0) {
        return decodeURIComponent(part.substring(name.length + 1));
      }
    }
    return "";
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    var token = meta ? meta.getAttribute("content") || "" : "";
    if (!token || token === "NotSupported") {
      token = getCookie("csrftoken");
    }
    return token;
  }

  function initializeNavigation() {
    var toggle = document.querySelector("[data-nav-toggle]");
    var nav = document.getElementById("primary-nav");
    if (toggle && nav) {
      toggle.addEventListener("click", function () {
        var isOpen = nav.classList.toggle("is-open");
        toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
      });
      nav.addEventListener("click", function (event) {
        if (event.target.closest("a")) {
          nav.classList.remove("is-open");
          toggle.setAttribute("aria-expanded", "false");
        }
      });
    }
    var doctorSelect = document.querySelector("[data-doctor-select]");
    if (doctorSelect) {
      doctorSelect.addEventListener("change", function () {
        if (doctorSelect.value) {
          window.location.assign("/appointments/book/" + doctorSelect.value + "/");
        }
      });
    }
  }

  function initializeAnimations() {
    var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reducedMotion || !window.gsap) {
      return;
    }
    window.gsap.from(".gsap-reveal", {
      autoAlpha: 0,
      y: 24,
      duration: 0.7,
      stagger: 0.06,
      ease: "power2.out",
      clearProps: "all"
    });
  }

  function numberList(value) {
    return String(value || "")
      .split(",")
      .map(function (item) {
        return Number(item.trim());
      })
      .filter(function (item) {
        return Number.isFinite(item);
      });
  }

  function labelList(value) {
    return String(value || "")
      .split(",")
      .map(function (item) {
        return item.trim();
      })
      .filter(Boolean);
  }

  function initializeCharts() {
    if (!window.Chart) {
      return;
    }
    window.Chart.defaults.color = "#8fa0b8";
    window.Chart.defaults.font.family = "Inter, Segoe UI, sans-serif";
    var charts = {};
    var canvases = document.querySelectorAll("canvas[data-chart]");
    canvases.forEach(function (canvas) {
      var type = canvas.getAttribute("data-chart");
      var config = {
        type: type,
        data: {
          labels: labelList(canvas.getAttribute("data-labels")),
          datasets: [
            {
              label: canvas.getAttribute("data-label") || "Metrics",
              data: numberList(canvas.getAttribute("data-values")),
              backgroundColor:
                type === "doughnut"
                  ? ["#d8b46a", "#c8d3e2", "#e06b72"]
                  : "rgba(216, 180, 106, 0.55)",
              borderColor: "#d8b46a",
              borderWidth: 1,
              borderRadius: 6,
              tension: 0.35,
              fill: type === "line"
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              labels: {
                boxWidth: 12,
                usePointStyle: true
              }
            }
          },
          scales: type === "doughnut" ? undefined : {
            x: {
              grid: {
                color: "rgba(206, 221, 240, 0.08)"
              }
            },
            y: {
              beginAtZero: true,
              grid: {
                color: "rgba(206, 221, 240, 0.08)"
              }
            }
          }
        }
      };
      charts[canvas.id || canvas.getAttribute("data-label") || String(canvas.index)] = new window.Chart(canvas, config);
    });
    window.NexaFlow.charts = charts;
  }

  window.NexaFlow = {
    csrfToken: csrfToken,
    getCookie: getCookie,
    charts: {},
    reducedMotion: function () {
      return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    }
  };

  document.addEventListener("DOMContentLoaded", function () {
    initializeNavigation();
    initializeAnimations();
    initializeCharts();
  });
})();
