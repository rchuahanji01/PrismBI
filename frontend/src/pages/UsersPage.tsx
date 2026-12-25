import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { api } from "@/services/api";
import type { User, UserRole } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { formatDateTime } from "@/lib/utils";

const ROLES: UserRole[] = ["ADMIN", "REPORT_CREATOR", "REPORT_EXECUTOR", "REPORT_REVIEWER", "REPORT_VIEWER"];

export function UsersPage() {
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("REPORT_VIEWER");
  const [error, setError] = useState<string | null>(null);

  const { data: users = [], isLoading } = useQuery({
    queryKey: ["users"],
    queryFn: async () => (await api.get<User[]>("/users")).data,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      await api.post("/users", { username, email, full_name: fullName, password, role });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      setShowForm(false);
      setUsername("");
      setEmail("");
      setFullName("");
      setPassword("");
      setError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(detail || "Failed to create user");
    },
  });

  const toggleActiveMutation = useMutation({
    mutationFn: async (u: User) => {
      await api.patch(`/users/${u.id}`, { is_active: !u.is_active });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["users"] }),
  });

  const recoverMutation = useMutation({
    mutationFn: async ({ id, body }: { id: number; body: { unlock?: boolean; reset_mfa?: boolean } }) => {
      await api.patch(`/users/${id}`, body);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["users"] }),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight">User Management</h1>
          <p className="text-xs text-muted-foreground">Manage platform accounts and RBAC roles.</p>
        </div>
        <Button size="sm" onClick={() => setShowForm((s) => !s)}>
          <UserPlus className="h-4 w-4" />
          <span>{showForm ? "Cancel" : "Add User"}</span>
        </Button>
      </div>

      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>Create User</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {error && <div className="md:col-span-3 text-xs text-destructive">{error}</div>}
              <Input placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} required />
              <Input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              <Input placeholder="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
              <Input
                type="password"
                placeholder="Password (12+, mixed case, digit, symbol)"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={12}
              />
              <select
                className="h-9 rounded-md border border-input bg-card px-3 text-sm"
                value={role}
                onChange={(e) => setRole(e.target.value as UserRole)}
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              <Button type="submit" disabled={createMutation.isPending}>
                Create Account
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Username</th>
                <th className="px-4 py-2.5 font-medium">Full Name</th>
                <th className="px-4 py-2.5 font-medium">Email</th>
                <th className="px-4 py-2.5 font-medium">Role</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Created</th>
                <th className="px-4 py-2.5 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    Loading users...
                  </td>
                </tr>
              ) : (
                users.map((u) => (
                  <tr key={u.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 font-medium">{u.username}</td>
                    <td className="px-4 py-2">{u.full_name}</td>
                    <td className="px-4 py-2 text-muted-foreground">{u.email}</td>
                    <td className="px-4 py-2">
                      <Badge variant="default">{u.role}</Badge>
                    </td>
                    <td className="px-4 py-2">
                      <Badge variant={u.is_active ? "success" : "danger"}>
                        {u.is_active ? "ACTIVE" : "DISABLED"}
                      </Badge>
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(u.created_at)}</td>
                    <td className="px-4 py-2 text-right space-x-1 whitespace-nowrap">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => recoverMutation.mutate({ id: u.id, body: { unlock: true } })}
                      >
                        Unlock
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          if (window.confirm(`Reset MFA for ${u.username}? Their sessions will end.`)) {
                            recoverMutation.mutate({ id: u.id, body: { reset_mfa: true } });
                          }
                        }}
                      >
                        Reset MFA
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => toggleActiveMutation.mutate(u)}
                        disabled={toggleActiveMutation.isPending}
                      >
                        {u.is_active ? "Disable" : "Enable"}
                      </Button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
