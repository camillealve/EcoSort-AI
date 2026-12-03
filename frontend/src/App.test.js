import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import App from "./App";

// The real scanner needs a camera; tests don't have one.
jest.mock("react-qr-barcode-scanner", () => () => null);

beforeEach(() => {
  global.fetch = jest.fn().mockResolvedValue({
    json: () =>
      Promise.resolve({
        product_type: "Water bottle",
        product_name: "Spring Water",
        material: "PET plastic",
        category: "Recycling",
        category_source: "Mississauga rules",
        found_in_database: true,
        explanation: "Rinse it.",
      }),
  });
});

test("renders the scanner page", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: /waste scanner/i })).toBeInTheDocument();
});

test("manual submit sends the chosen city and shows the result", async () => {
  render(<App />);

  fireEvent.change(screen.getByLabelText(/city/i), { target: { value: "Mississauga" } });
  fireEvent.change(screen.getByPlaceholderText(/enter barcode/i), { target: { value: "0123" } });
  fireEvent.click(screen.getByRole("button", { name: /submit/i }));

  expect(await screen.findByText("Spring Water")).toBeInTheDocument();
  const body = JSON.parse(global.fetch.mock.calls[0][1].body);
  expect(body).toEqual({ barcode: "0123", city: "Mississauga" });
});

test("submitting the same barcode twice sends two requests", async () => {
  render(<App />);

  fireEvent.change(screen.getByPlaceholderText(/enter barcode/i), { target: { value: "0123" } });
  fireEvent.click(screen.getByRole("button", { name: /submit/i }));
  fireEvent.click(screen.getByRole("button", { name: /submit/i }));

  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
});
