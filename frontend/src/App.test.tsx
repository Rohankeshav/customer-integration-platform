import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App", () => {
  it("renders the admin heading", () => {
    render(<App />);
    expect(screen.getByText("Customer integration admin")).toBeInTheDocument();
    expect(screen.getByText("Load tenants")).toBeInTheDocument();
  });
});
