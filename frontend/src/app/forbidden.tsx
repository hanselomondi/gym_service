import { ButtonLink } from "@/components/ui/button";
import { Eyebrow, Heading } from "@/components/ui/primitives";

/** Shown when a signed-in person opens an area their role in this gym doesn't allow. */
export default function Forbidden() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-6 px-8 py-16 max-sm:px-4">
      <Eyebrow>403</Eyebrow>
      <Heading as="h1" size="section">
        Not available to you
      </Heading>
      <p className="m-0 max-w-[52ch] leading-relaxed text-muted">
        Your role in this gym doesn&apos;t include this area. If you think it should, ask the
        gym&apos;s admin.
      </p>
      <div>
        <ButtonLink href="/">Go to your area</ButtonLink>
      </div>
    </main>
  );
}
