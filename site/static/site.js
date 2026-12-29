// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Two conveniences; every page reads the same without this file.
// 1. A "Copy" button on each code block.
// 2. The two recordings play by themselves while they are on screen, unless the visitor asked the
//    system for less motion. A button stops and starts them.
(function () {
  "use strict";

  if (navigator.clipboard) {
    document.querySelectorAll("pre").forEach(function (pre) {
      var box = pre.parentElement;
      if (!box.classList.contains("code")) {
        box = document.createElement("div");
        box.className = "code";
        pre.replaceWith(box);
        box.appendChild(pre);
      }
      var button = document.createElement("button");
      button.type = "button";
      button.className = "copy";
      button.textContent = "Copy";
      button.addEventListener("click", function () {
        navigator.clipboard.writeText(pre.textContent.trim()).then(function () {
          button.textContent = "Copied";
          setTimeout(function () {
            button.textContent = "Copy";
          }, 1600);
        });
      });
      box.appendChild(button);
    });
  }

  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calm || !("IntersectionObserver" in window)) {
    return; // the recordings keep their own controls and start only when asked
  }
  document.querySelectorAll("video.loop").forEach(function (video) {
    var stopped = false;
    var button = document.createElement("button");
    button.type = "button";
    button.className = "playpause";
    button.textContent = "Pause recording";
    button.addEventListener("click", function () {
      stopped = !stopped;
      if (stopped) {
        video.pause();
      } else {
        video.play();
      }
      button.textContent = stopped ? "Play recording" : "Pause recording";
    });
    video.removeAttribute("controls");
    video.after(button);
    new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting && !stopped) {
          video.play().catch(function () {
            video.setAttribute("controls", "");
          });
        } else {
          video.pause();
        }
      });
    }, { threshold: 0.25 }).observe(video);
  });
})();
