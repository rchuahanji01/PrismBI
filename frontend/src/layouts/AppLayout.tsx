import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  BarChart3,
  Database,
  Code2,
  FileSpreadsheet,
  Clock,
  History,
  CheckSquare,
  Send,
  Users,
  ShieldAlert,
  Settings,
  Share2,
  LogOut,
  Sun,
  Moon,
  Landmark,
} from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/", label: "Dashboards", icon: BarChart3 },
  { to: "/overview", label: "Overview", icon: LayoutDashboard },
  { to: "/data-sources", label: "Data Sources", icon: Database, roles: ["ADMIN", "REPORT_CREATOR"] },
  { to: "/designer", label: "Report Designer", icon: Code2, roles: ["ADMIN", "REPORT_CREATOR"] },
  { to: "/templates", label: "Report Templates", icon: FileSpreadsheet },
  { to: "/shared-with-me", label: "Shared With Me", icon: Share2 },
  { to: "/schedules", label: "Scheduled Reports", icon: Clock },
  { to: "/executions", label: "Execution History", icon: History },
  { to: "/approvals", label: "Approvals", icon: CheckSquare },
  { to: "/deliveries", label: "Deliveries", icon: Send },
  { to: "/users", label: "Users", icon: Users, roles: ["ADMIN"] },
  { to: "/audit-logs", label: "Audit Logs", icon: ShieldAlert, roles: ["ADMIN", "REPORT_REVIEWER"] },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [dark, setDark] = useState<boolean>(() => localStorage.getItem("bankflow_theme") === "dark");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("bankflow_theme", dark ? "dark" : "light");
  }, [dark]);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Sidebar */}
      <aside className="w-60 shrink-0 border-r bg-card flex flex-col">
        <div className="h-14 px-4 border-b flex items-center gap-2.5">
          <div className="h-8 w-8 rounded bg-primary text-primary-foreground flex items-center justify-center">
            <Landmark className="h-4 w-4" />
          </div>
          <div>
            <div className="font-bold text-sm tracking-tight">PrismBI</div>
            <div className="text-[11px] text-muted-foreground">Business Intelligence</div>
          </div>
        </div>

        <nav className="flex-1 p-2 space-y-0.5 overflow-y-auto">
          {NAV_ITEMS.filter((item) => !item.roles || (user && item.roles.includes(user.role))).map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium transition-colors",
                    isActive
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t space-y-2">
          <div className="px-2 py-1">
            <div className="text-xs font-semibold truncate">{user?.full_name}</div>
            <div className="text-[11px] text-muted-foreground truncate">
              {user?.username} · {user?.role}
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <Button variant="outline" size="sm" className="flex-1" onClick={() => setDark((d) => !d)}>
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              <span>{dark ? "Light" : "Dark"}</span>
            </Button>
            <Button variant="outline" size="sm" onClick={handleLogout} title="Sign out">
              <LogOut className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 overflow-y-auto">
        <div className="max-w-7xl mx-auto p-6">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
