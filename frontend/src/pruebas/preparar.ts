import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";
import { instalarObservador } from "./observador";

beforeEach(instalarObservador);
afterEach(cleanup);
