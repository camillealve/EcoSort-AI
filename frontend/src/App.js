import React, { useState } from "react";
import BarcodeScannerComponent from "react-qr-barcode-scanner";

// Cities with rules in ai-service/rules.json. Any other city still works,
// but the bin is then the AI's estimate instead of the city's rules.
const KNOWN_CITIES = ["Toronto", "Mississauga"];

export default function App() {

  const [result, setResult] = useState(null);
  const [barcode, setBarcode] = useState("");
  const [city, setCity] = useState(KNOWN_CITIES[0]);

  const [lastScanned, setLastScanned] = useState("");

  // The camera reports the same barcode on every frame, so camera scans skip
  // repeats; a manual submit always goes through.
  const handleScan = async (scannedBarcode, { fromCamera = false } = {}) => {
    if (!scannedBarcode) return;
    if (fromCamera && scannedBarcode === lastScanned) return;
    setLastScanned(scannedBarcode);
    setBarcode(scannedBarcode);

    try {
      const response = await fetch("http://localhost:5001/dispose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ barcode: scannedBarcode, city }),
      });
      const data = await response.json();
      setResult(data);
    } catch (err) {
      console.error("Error calling backend:", err);
    }
  };
  

  return (
    <div style={{ padding: 20 }}>
      <h1>Waste Scanner</h1>

      <label>
        City:{" "}
        <input
          list="known-cities"
          value={city}
          onChange={(e) => setCity(e.target.value)}
        />
        <datalist id="known-cities">
          {KNOWN_CITIES.map((name) => <option key={name} value={name} />)}
        </datalist>
      </label>

      <BarcodeScannerComponent
        onUpdate={(err, result) => {
          if (result) handleScan(result.text, { fromCamera: true });
        }}
      />
    
    <div style={{ marginTop: 20 }}>
  <input
    type="text"
    placeholder="Enter barcode manually"
    value={barcode}
    onChange={(e) => setBarcode(e.target.value)}
  />
  <button onClick={() => handleScan(barcode)}>Submit</button>
</div>  

      <p>Scanned barcode: {barcode}</p>

        {result && (
      <div style={{ marginTop: 20, padding: 10, border: "1px solid #ccc", borderRadius: 8 }}>
        <h2>Disposal Instructions</h2>
        {result.product_name && <p><strong>Product:</strong> {result.product_name}</p>}
        {result.found_in_database === false && (
          <p><em>Not found in the product database, so this result is a best guess.</em></p>
        )}
        <p><strong>Product Type:</strong> {result.product_type}</p>
        <p><strong>Material:</strong> {result.material}</p>
        <p>
          <strong>Category:</strong> {result.category}
          {result.category_source && <em> ({result.category_source})</em>}
        </p>
        <p><strong>Explanation:</strong> {result.explanation}</p>
      </div>
    )}
    </div>
  );
}
