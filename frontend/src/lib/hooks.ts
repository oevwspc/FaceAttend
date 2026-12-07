import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";

/** Seçim listeleri için sık kullanılan küçük sorgular. */
export function useCourses() {
  return useQuery({ queryKey: ["courses", "all"], queryFn: () => unwrap(api.GET("/api/v1/courses", { params: { query: { limit: 200 } } })) });
}
export function useClassrooms() {
  return useQuery({ queryKey: ["classrooms", "all"], queryFn: () => unwrap(api.GET("/api/v1/classrooms", { params: { query: { limit: 200 } } })) });
}
export function useTeachers(enabled = true) {
  return useQuery({ enabled, queryKey: ["teachers", "all"], queryFn: () => unwrap(api.GET("/api/v1/teachers", { params: { query: { limit: 200 } } })) });
}

/** Arama kutusu için gecikmeli değer. */
export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}
