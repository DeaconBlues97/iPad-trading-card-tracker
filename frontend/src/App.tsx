import { NavLink, Route, Routes } from "react-router-dom";
import Capture from "./pages/Capture";
import Collection from "./pages/Collection";
import Dashboard from "./pages/Dashboard";
import Deals from "./pages/Deals";
import SettingsPage from "./pages/Settings";

const tabs = [
  { to: "/", icon: "📷", label: "Capture" },
  { to: "/collection", icon: "🗂", label: "Collection" },
  { to: "/dashboard", icon: "📈", label: "Value" },
  { to: "/deals", icon: "🔎", label: "Deals" },
  { to: "/settings", icon: "⚙️", label: "Settings" },
];

export default function App() {
  return (
    <div className="app-shell">
      <div className="content">
        <Routes>
          <Route path="/" element={<Capture />} />
          <Route path="/collection" element={<Collection />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/deals" element={<Deals />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Routes>
      </div>
      <nav className="tabbar">
        {tabs.map((t) => (
          <NavLink key={t.to} to={t.to} end={t.to === "/"}
            className={({ isActive }) => (isActive ? "active" : "")}>
            <span className="icon">{t.icon}</span>
            {t.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
