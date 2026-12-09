import { redirect } from "next/navigation";

// The filing agent is the only page, so the home address opens it.
export default function Home() {
  redirect("/agent");
}
