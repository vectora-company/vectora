use std::{env, fs, path::PathBuf};

fn main() {
    let manifest = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap());
    let project = manifest.join("../pyproject.toml");
    println!("cargo:rerun-if-changed={}", project.display());
    let contents = fs::read_to_string(project).expect("read Vectora project metadata");
    let version = contents
        .split("[project]")
        .nth(1)
        .and_then(|section| {
            section
                .lines()
                .find_map(|line| line.strip_prefix("version = \""))
        })
        .and_then(|line| line.strip_suffix('"'))
        .expect("Vectora project version");
    println!("cargo:rustc-env=VECTORA_PRODUCT_VERSION={version}");
}
