// Applies the theme chosen in Settings before the first paint (src/shell/theme.ts keeps the
// key and values in step). A file, not an inline script: the CSP allows only script-src 'self'.
try {
  var theme = localStorage.getItem('aipm.theme')
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme
} catch {
  // Storage blocked: follow the system.
}
