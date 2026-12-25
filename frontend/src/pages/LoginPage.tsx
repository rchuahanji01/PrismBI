import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Landmark, Lock } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { apiError } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [otp, setOtp] = useState("");
  const [needsOtp, setNeedsOtp] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(username, password, otp);
      navigate("/");
    } catch (err) {
      const detail = apiError(err, "Sign-in failed. Please try again.");
      if (detail === "MFA_REQUIRED") {
        setNeedsOtp(true);
      } else {
        setError(detail);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2 text-center border-b pb-6">
          <div className="mx-auto h-11 w-11 rounded-md bg-primary text-primary-foreground flex items-center justify-center">
            <Landmark className="h-6 w-6" />
          </div>
          <CardTitle className="text-xl font-bold">PrismBI</CardTitle>
          <p className="text-xs text-muted-foreground">
            Enterprise Banking Report Automation Platform
          </p>
        </CardHeader>
        <CardContent className="pt-6">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-700 dark:text-red-400">
                {error}
              </div>
            )}
            <div className="space-y-1.5">
              <label className="text-xs font-medium">Username</label>
              <Input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="admin"
                autoComplete="username"
                required
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium">Password</label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="current-password"
                required
              />
            </div>
            {needsOtp && (
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Authentication code</label>
                <Input
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  autoFocus
                  required
                />
              </div>
            )}
            <Button type="submit" className="w-full" disabled={submitting}>
              <Lock className="h-4 w-4" />
              <span>{submitting ? "Signing in..." : "Sign In"}</span>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
