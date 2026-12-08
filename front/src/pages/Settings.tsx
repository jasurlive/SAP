import { useId, useState, type FormEvent, type ReactNode } from "react";
import { FiCheck, FiLogOut, FiMaximize, FiMinimize } from "react-icons/fi";
import { useTheme } from "../hooks/LOCAL/useTheme";
import { useFullscreen } from "../hooks/LOCAL/useFullscreen";
import { useLocale } from "../hooks/LOCAL/useLocale";
import { api, errorText, fieldErrors } from "../lib/api";
import { clearSession, setSession, useAuth } from "../lib/auth";
import { useNavigate } from "react-router";
import { isDarkTheme, type Theme } from "../lib/themes";
import type { Meta, User } from "../lib/types";
import { useGet } from "../hooks/GET/useGet";
import { LOCALES, LOCALE_CODES, type MessageKey } from "../locales";
import { THEME_ICONS } from "../shared/ThemeIcons";
import "../css/settings.css";

// keep in sync with the shortcuts in Sidebar.tsx, RecordList.tsx and RecordForm.tsx
const SHORTCUTS: { keys: string[]; action: MessageKey }[] = [
  { keys: ["Ctrl", "J"], action: "settings.shortcut.theme" },
  { keys: ["`"], action: "settings.shortcut.sidebar" },
  { keys: ["Space"], action: "settings.shortcut.sidebar" },
  { keys: ["/"], action: "settings.shortcut.search" },
  { keys: ["N"], action: "settings.shortcut.new" },
  { keys: ["Ctrl", "S"], action: "settings.shortcut.save" },
];

function Section({ title, className = "", children }: { title: string; className?: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className={`settings-section ${className}`} aria-labelledby={id}>
      <h2 id={id} className="settings-section-title">{title}</h2>
      {children}
    </section>
  );
}

// a tile that renders in its own palette (data-theme scopes the CSS variables)
function ThemeTile({ t, label, active, onPick }: { t: Theme; label: string; active: boolean; onPick: () => void }) {
  return (
    <button type="button" role="radio" aria-checked={active} aria-label={label} className="theme-tile" onClick={onPick}>
      <span className="theme-preview" data-theme={t} aria-hidden="true">
        <span className="theme-preview-side" />
        <span className="theme-preview-body">
          <span className="theme-preview-line is-strong" />
          <span className="theme-preview-line" />
          <span className="theme-preview-chip" />
        </span>
      </span>
      <span className="theme-tile-label">
        {THEME_ICONS[t]}
        {label}
        {active && <FiCheck className="theme-tile-check" />}
      </span>
    </button>
  );
}

function ChangePassword() {
  const { t } = useLocale();
  const minLength = useGet<Meta>("/meta/").data?.accounts.password_min_length ?? 1; // SIMPLE_PASSWORDS in back/.env
  const [oldPassword, setOld] = useState("");
  const [newPassword, setNew] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    setDone(false);
    try {
      const res = await api.post<{ token: string; user: User }>("/auth/change-password/", {
        old_password: oldPassword,
        new_password: newPassword,
      });
      setSession({ token: res.token, user: res.user }); // the old token stopped working
      setOld("");
      setNew("");
      setDone(true);
    } catch (err) {
      const fields = fieldErrors(err);
      setErrors(Object.keys(fields).length ? fields : { new_password: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="settings-card ui-form" onSubmit={submit}>
      <div className="ui-form-row">
        <label className="ui-field">
          <span>{t("settings.currentPassword")}</span>
          <input className="ui-control" type="password" autoComplete="current-password" required value={oldPassword} onChange={(e) => setOld(e.target.value)} />
          {errors.old_password && <small className="dform-error">{errors.old_password}</small>}
        </label>
        <label className="ui-field">
          <span>{t("settings.newPassword")}</span>
          <input className="ui-control" type="password" autoComplete="new-password" required minLength={minLength} value={newPassword} onChange={(e) => setNew(e.target.value)} />
          {(errors.new_password || errors.detail) && <small className="dform-error">{errors.new_password || errors.detail}</small>}
        </label>
      </div>
      {done && <p className="try-ok">{t("settings.passwordChanged")}</p>}
      <div className="ui-form-actions">
        <button className="btn btn-primary" disabled={busy || !oldPassword || !newPassword}>
          {busy ? t("common.saving") : t("settings.changePassword")}
        </button>
      </div>
    </form>
  );
}

export default function Settings() {
  const { theme, setTheme, themes } = useTheme();
  const { fullscreen, toggleFullscreen, supported } = useFullscreen();
  const { locale, setLocale, t } = useLocale();
  const { user } = useAuth();
  const navigate = useNavigate();

  const groups = [
    { label: t("settings.light"), list: themes.filter((th) => !isDarkTheme(th)) },
    { label: t("settings.dark"), list: themes.filter(isDarkTheme) },
  ];

  return (
    <div className="page-container settings">
      <header className="settings-head">
        <h1 className="page-title">{t("settings.title")}</h1>
        {LOCALE_CODES.length > 1 && (
          <div role="radiogroup" aria-label={t("settings.language")} className="lang-list">
            {LOCALE_CODES.map((code) => {
              const { name, flag: Flag } = LOCALES[code];
              return (
                <button key={code} type="button" role="radio" aria-checked={code === locale} lang={code} aria-label={name} title={name}
                  className="lang-option" onClick={() => setLocale(code)}>
                  <Flag />
                  <span>{code.toUpperCase()}</span>
                </button>
              );
            })}
          </div>
        )}
      </header>

      <Section title={t("settings.account")}>
        <div className="settings-card settings-account">
          <p>
            <strong>{user?.display_name}</strong> · <span className="mono">{user?.username}</span> · {user?.role}
            {user?.email && ` · ${user.email}`}
          </p>
          <button type="button" className="btn" onClick={() => { clearSession(); navigate("/login"); }}>
            <FiLogOut /> {t("menu.logout")}
          </button>
        </div>
        <ChangePassword />
      </Section>

      <Section title={t("settings.theme")}>
        <div role="radiogroup" aria-label={t("settings.theme")} className="settings-card theme-groups">
          {groups.map((g) => (
            <div key={g.label}>
              <span className="settings-label">{g.label}</span>
              <div className="theme-grid">
                {g.list.map((th) => (
                  <ThemeTile key={th} t={th} label={t(`theme.${th}`)} active={th === theme} onPick={() => setTheme(th)} />
                ))}
              </div>
            </div>
          ))}
        </div>
      </Section>

      <Section title={t("settings.display")}>
        {supported ? (
          <button type="button" role="switch" aria-checked={fullscreen} className="settings-card settings-switch" onClick={toggleFullscreen}>
            <span className="settings-switch-icon">{fullscreen ? <FiMinimize /> : <FiMaximize />}</span>
            <span className="settings-switch-text">
              {t("settings.fullscreen")}
              <small>{t("settings.fullscreenHint")}</small>
            </span>
            <span className="settings-knob" />
          </button>
        ) : (
          <p className="settings-card page-text">{t("settings.fullscreenUnsupported")}</p>
        )}
      </Section>

      <Section title={t("settings.shortcuts")} className="settings-shortcuts">
        <ul className="settings-card settings-rows">
          {SHORTCUTS.map((s) => (
            <li key={s.action}>
              <span>{t(s.action)}</span>
              <span className="shortcut-keys">
                {s.keys.map((k) => (
                  <kbd key={k}>{k}</kbd>
                ))}
              </span>
            </li>
          ))}
        </ul>
        <p className="settings-note">{t("settings.shortcutsHint")}</p>
      </Section>
    </div>
  );
}
