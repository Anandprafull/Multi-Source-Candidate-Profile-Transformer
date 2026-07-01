import "./globals.css";

export const metadata = {
  title: "Candidate Profile Merger & Transformer",
  description: "Upload candidate files and merge them into a confidence-scored canonical profile.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
