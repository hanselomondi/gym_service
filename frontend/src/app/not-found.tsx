import { ButtonLink } from "@/components/ui/button";
import { Eyebrow, Heading } from "@/components/ui/primitives";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-6 px-8 py-16 max-sm:px-4">
      <Eyebrow>404</Eyebrow>
      <Heading as="h1" size="section">
        Not found
      </Heading>
      <p className="m-0 max-w-[52ch] leading-relaxed text-muted">
        This page doesn&apos;t exist, or it belongs to a gym you aren&apos;t part of. Check the
        address, or go back to your gyms.
      </p>
      <div>
        <ButtonLink href="/">Go to your gyms</ButtonLink>
      </div>
    </main>
  );
}
