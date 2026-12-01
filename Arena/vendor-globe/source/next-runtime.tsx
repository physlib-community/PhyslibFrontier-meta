import type { AnchorHTMLAttributes } from "react";
import { officialUrl } from "./official-site";

export default function Link({ href = "", ...rest }: AnchorHTMLAttributes<HTMLAnchorElement>) {
  return <a {...rest} href={officialUrl(href)} />;
}
