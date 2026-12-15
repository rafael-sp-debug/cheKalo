import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Comprobante, claveDeRuta } from "./components/Comprobante";
import "./estilos.css";

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("Falta el elemento #raiz en index.html");
const clave = claveDeRuta(window.location.pathname);
createRoot(raiz).render(<StrictMode>{clave === null ? <App /> : <Comprobante clave={clave} />}</StrictMode>);
