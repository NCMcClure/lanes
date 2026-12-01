import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import {
  type Theme,
  applyTheme,
  onSystemThemeChange,
  readPref,
  resolveTheme,
  systemPrefersDark,
  togglePref,
  writePref,
} from "@/lib/theme"

function currentTheme(): Theme {
  return resolveTheme(readPref(), systemPrefersDark())
}

/**
 * Flips light and dark; the button names the theme it switches to. The stored
 * choice is an override only (theme.ts), so with none stored a change of the
 * system theme is followed live. Pair it with THEME_INIT_SCRIPT in <head>.
 */
function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(currentTheme)

  useEffect(
    () =>
      onSystemThemeChange(() => {
        const next = currentTheme()
        applyTheme(next)
        setTheme(next)
      }),
    []
  )

  const other: Theme = theme === "dark" ? "light" : "dark"

  function toggle() {
    const systemDark = systemPrefersDark()
    const pref = togglePref(theme, systemDark)
    const next = resolveTheme(pref, systemDark)
    writePref(pref)
    applyTheme(next)
    setTheme(next)
  }

  return (
    <Button type="button" variant="outline" onClick={toggle} aria-label={`Switch to ${other} theme`}>
      {other}
    </Button>
  )
}

export { ThemeToggle }
export default ThemeToggle
