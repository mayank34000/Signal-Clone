export default function Home() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#f4f7f6] px-6 text-[#1b1d1c]">
      <section className="max-w-lg text-center">
        <div
          aria-hidden="true"
          className="mx-auto mb-6 flex size-16 items-center justify-center rounded-full bg-[#3a76f0] text-3xl font-semibold text-white"
        >
          S
        </div>
        <h1 className="text-4xl font-semibold tracking-tight">Signal Messenger</h1>
        <p className="mt-4 text-lg leading-7 text-[#5b625f]">
          A private and simple place to stay connected.
        </p>
      </section>
    </main>
  );
}
