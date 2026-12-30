// SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Two conveniences; every page reads the same without this file.
// 1. A "Copy" button on each code block. Where the browser refuses the clipboard, the button selects the
//    commands instead, so one key press copies them.
// 2. The recordings marked "loop" play by themselves while they are on screen, unless the visitor asked the
//    system for less motion. A button stops and starts them.
(function () {
  "use strict";

  function select(pre, button) {
    var range = document.createRange();
    range.selectNodeContents(pre);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    button.textContent = "Selected: now copy";
  }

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
    button.setAttribute("aria-label", "Copy these commands");
    button.addEventListener("click", function () {
      var done = function () {
        button.textContent = "Copied";
        button.classList.add("done");
      };
      var reset = function () {
        setTimeout(function () {
          button.textContent = "Copy";
          button.classList.remove("done");
        }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(pre.textContent.trim()).then(done, function () {
          select(pre, button);
        }).then(reset);
      } else {
        select(pre, button);
        reset();
      }
    });
    box.appendChild(button);
  });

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
