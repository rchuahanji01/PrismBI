import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/services/api";
import type { DeliveryConfigItem, DeliveryLogItem, ReportDefinition } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/ui/status-badge";
import { apiError, formatDateTime } from "@/lib/utils";

export function DeliveriesPage() {
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [reportId, setReportId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [deliveryType, setDeliveryType] = useState<"LOCAL" | "EMAIL" | "SFTP">("LOCAL");
  const [destination, setDestination] = useState("mis-archive");
  const [sftp, setSftp] = useState({ username: "", remote_dir: "/upload", host_key_sha256: "", port: "22" });
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);

  const { data: reports = [] } = useQuery({
    queryKey: ["reports"],
    queryFn: async () => {
      const list = (await api.get<ReportDefinition[]>("/reports")).data;
      if (list.length > 0 && reportId === "") setReportId(list[0].id);
      return list;
    },
  });

  const { data: configs = [] } = useQuery({
    queryKey: ["delivery-configs"],
    queryFn: async () => (await api.get<DeliveryConfigItem[]>("/deliveries/configs")).data,
  });

  const { data: logs = [] } = useQuery({
    queryKey: ["delivery-logs"],
    queryFn: async () => (await api.get<DeliveryLogItem[]>("/deliveries/logs")).data,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      await api.post("/deliveries/configs", {
        report_id: Number(reportId),
        name,
        delivery_type: deliveryType,
        destination,
        config_json: deliveryType === "SFTP" ? { ...sftp, port: Number(sftp.port) } : null,
        secret: deliveryType === "SFTP" ? secret : null,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["delivery-configs"] });
      setShowForm(false);
      setName("");
      setSecret("");
      setError(null);
    },
    onError: (err: unknown) => setError(apiError(err, "Could not save the destination")),
  });

  const retryMutation = useMutation({
    mutationFn: async (logId: number) => {
      await api.post(`/deliveries/logs/${logId}/retry`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["delivery-logs"] }),
    onError: (err: unknown) => setError(apiError(err, "Retry failed")),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Deliveries</h1>
          <p className="text-xs text-muted-foreground">
            Configure local archive, SMTP email, and SFTP delivery destinations and inspect delivery logs.
          </p>
        </div>
        <Button size="sm" onClick={() => setShowForm((s) => !s)}>
          <Plus className="h-4 w-4" />
          <span>{showForm ? "Cancel" : "Add Destination"}</span>
        </Button>
      </div>

      {error && <div className="text-xs text-destructive">{error}</div>}

      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>New Delivery Destination</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-5 gap-3">
              <select
                className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                value={reportId}
                onChange={(e) => setReportId(Number(e.target.value))}
                required
              >
                {reports.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
              <Input placeholder="Config Name" value={name} onChange={(e) => setName(e.target.value)} required />
              <select
                className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                value={deliveryType}
                onChange={(e) => setDeliveryType(e.target.value as "LOCAL" | "EMAIL" | "SFTP")}
              >
                <option value="LOCAL">LOCAL</option>
                <option value="EMAIL">EMAIL</option>
                <option value="SFTP">SFTP</option>
              </select>
              <Input
                placeholder="Destination (folder, email, or SFTP host)"
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                required
              />
              <Button type="submit" disabled={createMutation.isPending}>
                Save
              </Button>
              {deliveryType === "SFTP" && (
                <>
                  <Input placeholder="SFTP username" value={sftp.username} onChange={(e) => setSftp({ ...sftp, username: e.target.value })} required />
                  <Input type="password" placeholder="SFTP password" autoComplete="new-password" value={secret} onChange={(e) => setSecret(e.target.value)} required />
                  <Input placeholder="Remote directory" value={sftp.remote_dir} onChange={(e) => setSftp({ ...sftp, remote_dir: e.target.value })} required />
                  <Input type="number" placeholder="Port" value={sftp.port} onChange={(e) => setSftp({ ...sftp, port: e.target.value })} required />
                  <Input placeholder="Host key SHA256:..." value={sftp.host_key_sha256} onChange={(e) => setSftp({ ...sftp, host_key_sha256: e.target.value })} required />
                </>
              )}
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Configured Destinations</CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="px-4 py-2.5 font-medium">Report ID</th>
                <th className="px-4 py-2.5 font-medium">Type</th>
                <th className="px-4 py-2.5 font-medium">Destination</th>
                <th className="px-4 py-2.5 font-medium">Pattern</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {configs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-4 text-center text-muted-foreground">
                    No delivery destinations configured.
                  </td>
                </tr>
              ) : (
                configs.map((c) => (
                  <tr key={c.id}>
                    <td className="px-4 py-2 font-medium">{c.name}</td>
                    <td className="px-4 py-2 font-mono">#{c.report_id}</td>
                    <td className="px-4 py-2">{c.delivery_type}</td>
                    <td className="px-4 py-2 font-mono">{c.destination}</td>
                    <td className="px-4 py-2 font-mono text-muted-foreground">{c.filename_pattern}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Delivery History</CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Log ID</th>
                <th className="px-4 py-2.5 font-medium">Execution</th>
                <th className="px-4 py-2.5 font-medium">Type</th>
                <th className="px-4 py-2.5 font-medium">Destination</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Delivered At</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-4 text-center text-muted-foreground">
                    No delivery attempts recorded yet.
                  </td>
                </tr>
              ) : (
                logs.map((l) => (
                  <tr key={l.id}>
                    <td className="px-4 py-2 font-mono">#{l.id}</td>
                    <td className="px-4 py-2 font-mono">Exec #{l.execution_id}</td>
                    <td className="px-4 py-2">{l.delivery_type}</td>
                    <td className="px-4 py-2 font-mono">{l.destination}</td>
                    <td className="px-4 py-2">
                      <StatusBadge status={l.status} />
                      {l.status === "FAILED" && (
                        <Button variant="outline" size="sm" className="ml-2" onClick={() => retryMutation.mutate(l.id)} disabled={retryMutation.isPending}>
                          Retry
                        </Button>
                      )}
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(l.delivered_at || l.created_at)}</td>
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
