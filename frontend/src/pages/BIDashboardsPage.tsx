import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, ExternalLink, Plus, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import type { BIDashboardItem } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { formatDateTime } from "@/lib/utils";

export function BIDashboardsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const { data: dashboards = [], isLoading } = useQuery({
    queryKey: ["bi-dashboards"],
    queryFn: async () => (await api.get<BIDashboardItem[]>("/dashboards")).data,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      const res = await api.post<BIDashboardItem>("/dashboards", {
        name,
        description: description || null,
        widgets: [],
        global_filters: [],
      });
      return res.data;
    },
    onSuccess: (dash) => {
      queryClient.invalidateQueries({ queryKey: ["bi-dashboards"] });
      navigate(`/bi-dashboards/${dash.id}`);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/dashboards/${id}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bi-dashboards"] }),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight">BI Dashboards</h1>
          <p className="text-xs text-muted-foreground">
            Create interactive Power BI–style multi-widget dashboards across SQL reports and uploaded Excel/CSV datasets.
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={() => navigate("/bi-dashboards/new")}>
            <Plus className="h-4 w-4" />
            <span>From Template</span>
          </Button>
          <Button size="sm" variant="outline" onClick={() => setShowForm((s) => !s)}>
            <span>{showForm ? "Cancel" : "Blank Dashboard"}</span>
          </Button>
        </div>
      </div>

      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>Create BI Dashboard</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <Input
                placeholder="Dashboard Name (e.g. Branch Treasury KPIs)"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
              <Input
                placeholder="Description (optional)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
              <Button type="submit" disabled={createMutation.isPending}>
                Create & Open Studio
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {isLoading ? (
        <div className="text-xs text-muted-foreground">Loading BI dashboards...</div>
      ) : dashboards.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-muted-foreground">
            No BI dashboards created yet. Click "From Template" to build one from your data.
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {dashboards.map((d) => (
            <Card key={d.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <BarChart3 className="h-4 w-4 text-primary shrink-0" />
                    <CardTitle className="text-sm">{d.name}</CardTitle>
                  </div>
                  <Badge variant="default">{(d.widgets || []).length} widgets</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 flex-1 flex flex-col justify-between text-xs">
                <p className="text-muted-foreground">{d.description || "Interactive multi-widget BI dashboard."}</p>
                <div className="flex items-center justify-between pt-2 border-t">
                  <span className="text-[11px] text-muted-foreground">Updated {formatDateTime(d.updated_at)}</span>
                  <div className="flex items-center gap-1">
                    <Button size="sm" onClick={() => navigate(`/bi-dashboards/${d.id}`)}>
                      <ExternalLink className="h-3.5 w-3.5" />
                      <span>Open</span>
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => deleteMutation.mutate(d.id)}>
                      <Trash2 className="h-3.5 w-3.5 text-destructive" />
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
