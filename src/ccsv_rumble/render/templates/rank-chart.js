// Purely additive (constitution Principle IV): without this script the chart
// still shows every line, the top six, and hover tracing. It adds keyboard
// and tap selection, which keeps one team traced until it is tapped again.
(function () {
  var chart = document.getElementById("rank-chart");
  if (!chart) return;
  var selected = null;
  var home = null;

  function select(team) {
    if (selected) {
      selected.classList.remove("selected");
      selected.setAttribute("aria-pressed", "false");
      // Back to its place, so the top six draw over it again.
      chart.insertBefore(selected, home);
    }
    selected = team === selected ? null : team;
    if (selected) {
      home = selected.nextSibling;
      selected.classList.add("selected");
      selected.setAttribute("aria-pressed", "true");
      chart.appendChild(selected);
    }
  }

  Array.prototype.forEach.call(chart.querySelectorAll(".team"), function (team) {
    team.setAttribute("tabindex", "0");
    team.setAttribute("role", "button");
    team.setAttribute("aria-pressed", "false");
    team.addEventListener("click", function () { select(team); });
    team.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        select(team);
      }
    });
  });
})();
