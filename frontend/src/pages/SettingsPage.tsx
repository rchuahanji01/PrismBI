import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/hooks/useAuth";
import { AccountSecurity } from "@/pages/AccountSecurity";

export function SettingsPage() {
  const { user } = useAuth();

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Settings</h1>
        <p className="text-xs text-muted-foreground">Platform configuration and security posture.</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Active Session</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Username</span>
              <span className="font-medium">{user?.username}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Role</span>
              <span className="font-medium">{user?.role}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Email</span>
              <span className="font-medium">{user?.email}</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Security & Execution Guardrails</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-muted-foreground">SQL Policy</span>
              <span className="font-medium">Parsed SELECT / WITH only</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Credential Encryption</span>
              <span className="font-medium">Fernet AES-128-CBC + HMAC</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Maker-Checker</span>
              <span className="font-medium">Enforced (Maker != Checker)</span>
            </div>
          </CardContent>
        </Card>
      </div>

      <AccountSecurity />
    </div>
  );
}
