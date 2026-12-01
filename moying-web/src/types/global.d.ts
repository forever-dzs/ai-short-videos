import "axios";

declare module "axios" {
  interface AxiosRequestConfig {
    skip_error_modal?: boolean;
  }
}
