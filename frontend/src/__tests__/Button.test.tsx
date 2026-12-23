import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../design-system/components/Button";

describe("Button", () => {
  it("invokes onClick when enabled", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Place Bid</Button>);

    const btn = screen.getByRole("button", { name: "Place Bid" });
    expect(btn).toBeEnabled();
    expect(btn.className).toContain("focus-visible:ring-2");

    fireEvent.click(btn);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("blocks interaction when disabled", () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Disabled Bid
      </Button>,
    );

    const btn = screen.getByRole("button", { name: "Disabled Bid" });
    expect(btn).toBeDisabled();
    fireEvent.click(btn);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("sets aria-busy and disables interaction when loading", () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Submitting
      </Button>,
    );

    const btn = screen.getByRole("button", { name: "Submitting" });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
    fireEvent.click(btn);
    expect(onClick).not.toHaveBeenCalled();
  });
});
