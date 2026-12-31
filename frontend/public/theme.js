// Applies a saved dark-mode preference before the first paint, so that returning visitors don't see a
// flash of light mode. Kept in sync with the 'tablesleuth.colorScheme' key that ThemeProvider reads
// (src/stores/theme.tsx). A file of its own, because the page allows no scripts inside of it.
try {
  if (JSON.parse(localStorage.getItem('tablesleuth.colorScheme')) === 'dark') {
    document.documentElement.classList.add('dark')
    document.documentElement.style.colorScheme = 'dark'
  }
} catch {}
