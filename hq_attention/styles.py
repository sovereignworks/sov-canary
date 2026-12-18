"""Inline attention board styles."""

STYLE = """
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #f4f6f5;
  color: #172f36;
  font: 1rem/1.55 system-ui, sans-serif;
  overflow-wrap: anywhere;
}
main { max-width: 46rem; margin: auto; padding: 1rem; }
h1, h2, h3 { line-height: 1.25; margin: 0; }
h1 { font-size: 2rem; letter-spacing: -.035em; }
h2 { margin: 2rem 0 .75rem; }
h3 { font-size: 1.2rem; margin-top: .3rem; }
p, ul { margin: .5rem 0 0; }
ul { padding-left: 1.25rem; }
[hidden] { display: none !important; }
select, input, button {
  font: inherit; min-height: 44px; min-width: 44px; max-width: 100%;
  padding: .4rem .65rem; border: 1px solid #485e65; border-radius: .5rem;
}
label { display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr); }
.controls {
  display: grid;
  grid-template-columns: auto minmax(44px, 1fr) auto;
  align-items: end;
  gap: .5rem;
  margin-top: .5rem;
}
input { width: 100%; }
nav { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: .5rem; }
a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: .5rem .85rem;
  border-radius: 1.5rem;
  background: #dceee9;
  color: #09544b;
  font-weight: 600;
  text-underline-offset: .2em;
}
a:hover { background: #c7e4dc; }
a:focus-visible, select:focus-visible, input:focus-visible, button:focus-visible,
article:target, .detail:target { outline: 3px solid #1164ad; outline-offset: 3px; }
article {
  margin-bottom: .85rem;
  padding: 1rem;
  background: white;
  border: 1px solid #d5dfdd;
  border-radius: .9rem;
  scroll-margin: 1rem;
}
.detail { scroll-margin: 1rem; }
article a { margin-top: .8rem; font-size: .9rem; }
.lane { color: #166054; font-weight: 700; font-size: .9rem; }
.late { color: #963812; }
.meta { color: #485e65; }
#first-action { background: #09544b; color: white; }
@media (max-width: 47.99rem) {
  main, article { padding: .75rem; }
  h1 { font-size: 1.5rem; }
  h2 { font-size: 1.25rem; margin: .75rem 0 .5rem; }
  header p, article a { margin-top: .25rem; }
  header nav {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  header a { justify-content: center; padding: .25rem; font-size: .9rem; }
  #first-action { grid-column: 1 / -1; }
}
@media (min-width: 48rem) {
  main { padding: 2rem; }
  article { padding: 1.35rem; }
}
@media print {
  body { background: white; color: black; font-size: 11pt; }
  main, article { padding: 0; border: none; }
  .controls, nav, article > a { display: none; }
  main:has(.detail:target) > header,
  main:has(.detail:target) > section:not(:has(.detail:target)),
  main:has(.detail:target) h2,
  main:has(.detail:target) article:not(:has(.detail:target)),
  main:has(.detail:target) .lane { display: none; }
  .detail:target { outline: none; }
  h3, strong { break-after: avoid; }
}
"""
